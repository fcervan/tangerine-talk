"use client";

import { useCallback, useEffect, useRef, useState } from "react";

export interface PlaybackAudio {
  audio_base64: string | null;
  content_type: string | null;
}

export interface RecordedVideo {
  blob: Blob;
  mimeType: string;
  durationMs: number;
  width: number;
  height: number;
}

export interface InterviewMedia {
  /** Fluxo da câmera para o preview local (mudo). */
  previewStream: MediaStream | null;
  recording: boolean;
  recordingError: "permission" | "unsupported" | null;
  recordingDurationMs: number;
  speaking: boolean;
  usingBrowserVoice: boolean;
  startRecording: () => Promise<boolean>;
  stopRecording: () => Promise<RecordedVideo | null>;
  discardRecording: () => void;
  speak: (text: string, audio: PlaybackAudio | null, language: string) => Promise<void>;
  stopSpeaking: () => void;
}

const MIME_CANDIDATES = [
  "video/webm;codecs=vp9,opus",
  "video/webm;codecs=vp8,opus",
  "video/webm",
  "video/mp4",
];

function pickMimeType(): string {
  if (typeof MediaRecorder === "undefined") return "";
  for (const candidate of MIME_CANDIDATES) {
    if (MediaRecorder.isTypeSupported(candidate)) return candidate;
  }
  return "";
}

function base64ToArrayBuffer(value: string): ArrayBuffer {
  const binary = atob(value);
  const bytes = new Uint8Array(binary.length);
  for (let index = 0; index < binary.length; index += 1) {
    bytes[index] = binary.charCodeAt(index);
  }
  return bytes.buffer;
}

/**
 * Mídia da entrevista: grava câmera + microfone e mixa a voz do entrevistador
 * (TTS) diretamente no áudio gravado, via Web Audio API. Sem câmera, cai na
 * reprodução normal do TTS pelo navegador (a entrevista continua).
 */
export function useInterviewMedia(): InterviewMedia {
  const [previewStream, setPreviewStream] = useState<MediaStream | null>(null);
  const [recording, setRecording] = useState(false);
  const [recordingError, setRecordingError] = useState<"permission" | "unsupported" | null>(null);
  const [recordingDurationMs, setRecordingDurationMs] = useState(0);
  const [speaking, setSpeaking] = useState(false);
  const [usingBrowserVoice, setUsingBrowserVoice] = useState(false);

  const streamRef = useRef<MediaStream | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const destRef = useRef<MediaStreamAudioDestinationNode | null>(null);
  const micSourceRef = useRef<MediaStreamAudioSourceNode | null>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const recorderMimeRef = useRef<string>("video/webm");
  const dimensionsRef = useRef<{ width: number; height: number }>({ width: 640, height: 480 });
  const startedAtRef = useRef<number>(0);
  const sourceRef = useRef<AudioBufferSourceNode | null>(null);
  const elementRef = useRef<HTMLAudioElement | null>(null);
  const utteranceRef = useRef<SpeechSynthesisUtterance | null>(null);
  const playbackTokenRef = useRef(0);
  const pendingSettleRef = useRef<(() => void) | null>(null);

  const stopSpeakingInternal = useCallback(() => {
    playbackTokenRef.current += 1;
    const source = sourceRef.current;
    sourceRef.current = null;
    if (source) {
      try {
        source.stop();
      } catch {
        // já parado
      }
    }
    const element = elementRef.current;
    elementRef.current = null;
    if (element) {
      element.onended = null;
      element.onerror = null;
      element.pause();
    }
    utteranceRef.current = null;
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
    const settle = pendingSettleRef.current;
    pendingSettleRef.current = null;
    setSpeaking(false);
    settle?.();
  }, []);

  const cleanupRecorder = useCallback(() => {
    recorderRef.current = null;
    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
    try {
      micSourceRef.current?.disconnect();
    } catch {
      // ignore
    }
    micSourceRef.current = null;
    destRef.current = null;
    const context = audioCtxRef.current;
    audioCtxRef.current = null;
    if (context && context.state !== "closed") {
      void context.close().catch(() => undefined);
    }
    setPreviewStream(null);
    setRecording(false);
  }, []);

  const discardRecording = useCallback(() => {
    const recorder = recorderRef.current;
    if (recorder && recorder.state !== "inactive") {
      recorder.onstop = null;
      recorder.ondataavailable = null;
      try {
        recorder.stop();
      } catch {
        // ignore
      }
    }
    chunksRef.current = [];
    cleanupRecorder();
  }, [cleanupRecorder]);

  const stopRecording = useCallback(async (): Promise<RecordedVideo | null> => {
    const recorder = recorderRef.current;
    if (!recorder) return null;
    const mimeType = recorderMimeRef.current;
    const durationMs = startedAtRef.current ? Date.now() - startedAtRef.current : 0;
    await new Promise<void>((resolve) => {
      if (recorder.state === "inactive") {
        resolve();
        return;
      }
      recorder.onstop = () => resolve();
      try {
        recorder.stop();
      } catch {
        resolve();
      }
    });
    const chunks = chunksRef.current;
    chunksRef.current = [];
    const blob = new Blob(chunks, { type: mimeType });
    setRecordingDurationMs(durationMs);
    cleanupRecorder();
    if (blob.size <= 0) return null;
    return {
      blob,
      mimeType,
      durationMs,
      width: dimensionsRef.current.width,
      height: dimensionsRef.current.height,
    };
  }, [cleanupRecorder]);

  const startRecording = useCallback(async (): Promise<boolean> => {
    if (recorderRef.current) return true;
    if (
      typeof navigator === "undefined" ||
      !navigator.mediaDevices?.getUserMedia ||
      typeof MediaRecorder === "undefined"
    ) {
      setRecordingError("unsupported");
      return false;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: {
          width: { ideal: 640 },
          height: { ideal: 480 },
          frameRate: { ideal: 15, max: 15 },
          facingMode: "user",
        },
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      });
      const AudioCtor =
        window.AudioContext ??
        (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
      if (!AudioCtor) throw new Error("no-audio-context");
      const context = new AudioCtor();
      await context.resume().catch(() => undefined);
      const destination = context.createMediaStreamDestination();
      if (stream.getAudioTracks().length > 0) {
        const micSource = context.createMediaStreamSource(stream);
        micSource.connect(destination);
        micSourceRef.current = micSource;
      }
      const mime = pickMimeType();
      const mixed = new MediaStream([
        ...stream.getVideoTracks(),
        ...destination.stream.getAudioTracks(),
      ]);
      const options: MediaRecorderOptions = {
        videoBitsPerSecond: 700_000,
        audioBitsPerSecond: 64_000,
      };
      if (mime) options.mimeType = mime;
      const recorder = new MediaRecorder(mixed, options);
      chunksRef.current = [];
      recorder.ondataavailable = (event) => {
        if (event.data && event.data.size > 0) chunksRef.current.push(event.data);
      };
      recorder.start(2000);
      streamRef.current = stream;
      audioCtxRef.current = context;
      destRef.current = destination;
      recorderRef.current = recorder;
      recorderMimeRef.current = recorder.mimeType || mime || "video/webm";
      const trackSettings = stream.getVideoTracks()[0]?.getSettings();
      dimensionsRef.current = {
        width: Math.round(trackSettings?.width ?? 640),
        height: Math.round(trackSettings?.height ?? 480),
      };
      startedAtRef.current = Date.now();
      setRecordingError(null);
      setPreviewStream(stream);
      setRecording(true);
      return true;
    } catch (error) {
      const name = error instanceof DOMException ? error.name : "";
      setRecordingError(
        name === "NotAllowedError" || name === "SecurityError" ? "permission" : "unsupported",
      );
      cleanupRecorder();
      return false;
    }
  }, [cleanupRecorder]);

  const speak = useCallback(
    (text: string, audio: PlaybackAudio | null, language: string): Promise<void> => {
      stopSpeakingInternal();
      const token = playbackTokenRef.current;
      setUsingBrowserVoice(false);
      return new Promise<void>((resolve) => {
        let settled = false;
        const settle = () => {
          if (settled) return;
          settled = true;
          if (pendingSettleRef.current === settle) pendingSettleRef.current = null;
          if (playbackTokenRef.current === token) {
            sourceRef.current = null;
            elementRef.current = null;
            utteranceRef.current = null;
            setSpeaking(false);
          }
          resolve();
        };
        pendingSettleRef.current = settle;

        const speakWithBrowser = () => {
          if (typeof window === "undefined" || !("speechSynthesis" in window)) {
            settle();
            return;
          }
          setUsingBrowserVoice(true);
          setSpeaking(true);
          window.speechSynthesis.cancel();
          const utterance = new SpeechSynthesisUtterance(text);
          utterance.lang = language;
          utterance.onend = settle;
          utterance.onerror = settle;
          utteranceRef.current = utterance;
          window.speechSynthesis.speak(utterance);
        };

        if (audio?.audio_base64) {
          const context = audioCtxRef.current;
          const destination = destRef.current;
          if (context && destination && context.state !== "closed") {
            setSpeaking(true);
            context
              .decodeAudioData(base64ToArrayBuffer(audio.audio_base64))
              .then((buffer) => {
                if (
                  playbackTokenRef.current !== token ||
                  !audioCtxRef.current ||
                  !destRef.current
                ) {
                  settle();
                  return;
                }
                const liveContext = audioCtxRef.current;
                const source = liveContext.createBufferSource();
                source.buffer = buffer;
                source.connect(liveContext.destination);
                source.connect(destRef.current);
                sourceRef.current = source;
                source.onended = settle;
                source.start();
              })
              .catch(() => {
                if (playbackTokenRef.current !== token) {
                  settle();
                  return;
                }
                setUsingBrowserVoice(false);
                speakWithBrowser();
              });
            return;
          }
          const element = new Audio(
            `data:${audio.content_type ?? "audio/mpeg"};base64,${audio.audio_base64}`,
          );
          elementRef.current = element;
          setSpeaking(true);
          element.onended = settle;
          element.onerror = () => {
            elementRef.current = null;
            if (playbackTokenRef.current === token) speakWithBrowser();
            else settle();
          };
          element.play().catch(() => {
            elementRef.current = null;
            if (playbackTokenRef.current === token) speakWithBrowser();
            else settle();
          });
          return;
        }
        speakWithBrowser();
      });
    },
    [stopSpeakingInternal],
  );

  useEffect(() => {
    return () => {
      stopSpeakingInternal();
      discardRecording();
    };
  }, [discardRecording, stopSpeakingInternal]);

  return {
    previewStream,
    recording,
    recordingError,
    recordingDurationMs,
    speaking,
    usingBrowserVoice,
    startRecording,
    stopRecording,
    discardRecording,
    speak,
    stopSpeaking: stopSpeakingInternal,
  };
}
