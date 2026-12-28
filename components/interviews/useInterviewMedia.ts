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

export interface InterviewMediaOptions {
  /** Interrompe a fala da IA quando o aluno começa a falar por cima. */
  bargeIn?: boolean;
  onBargeIn?: () => void;
}

type PlayResult = "played" | "failed" | "stopped";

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
  /** Toca uma sequência de áudios (frases do TTS) conforme chegam do stream. */
  speakChunks: (
    text: string,
    language: string,
    chunks: AsyncIterable<PlaybackAudio>,
  ) => Promise<void>;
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
export function useInterviewMedia(options: InterviewMediaOptions = {}): InterviewMedia {
  const { bargeIn = false, onBargeIn } = options;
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
  const playResolverRef = useRef<((result: PlayResult) => void) | null>(null);
  const micAnalyserRef = useRef<AnalyserNode | null>(null);
  // Microfone avulso para o barge-in quando não há gravação de vídeo ativa.
  const monitorStreamRef = useRef<MediaStream | null>(null);
  const monitorContextRef = useRef<AudioContext | null>(null);
  const monitorAnalyserRef = useRef<AnalyserNode | null>(null);
  const monitorRequestRef = useRef(false);
  const monitorTokenRef = useRef(0);
  const bargeInRafRef = useRef(0);
  const bargeInArmedRef = useRef(false);
  const bargeInStartRef = useRef(0);
  const bargeInLoudRef = useRef(0);
  const bargeInEnabledRef = useRef(false);
  const onBargeInRef = useRef<(() => void) | undefined>(undefined);

  useEffect(() => {
    bargeInEnabledRef.current = bargeIn;
    onBargeInRef.current = onBargeIn;
  }, [bargeIn, onBargeIn]);

  const stopBargeInMonitor = useCallback(() => {
    bargeInArmedRef.current = false;
    bargeInLoudRef.current = 0;
    if (bargeInRafRef.current) {
      cancelAnimationFrame(bargeInRafRef.current);
      bargeInRafRef.current = 0;
    }
  }, []);

  const closeMonitor = useCallback(() => {
    monitorTokenRef.current += 1;
    monitorAnalyserRef.current = null;
    monitorRequestRef.current = false;
    monitorStreamRef.current?.getTracks().forEach((track) => track.stop());
    monitorStreamRef.current = null;
    const context = monitorContextRef.current;
    monitorContextRef.current = null;
    if (context && context.state !== "closed") {
      void context.close().catch(() => undefined);
    }
  }, []);

  const ensureMonitor = useCallback(async () => {
    if (monitorAnalyserRef.current || monitorRequestRef.current) return;
    if (typeof navigator === "undefined" || !navigator.mediaDevices?.getUserMedia) return;
    monitorRequestRef.current = true;
    const token = monitorTokenRef.current;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      });
      if (monitorTokenRef.current !== token) {
        stream.getTracks().forEach((track) => track.stop());
        return;
      }
      const AudioCtor =
        window.AudioContext ??
        (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
      if (!AudioCtor) {
        stream.getTracks().forEach((track) => track.stop());
        monitorRequestRef.current = false;
        return;
      }
      const context = new AudioCtor();
      await context.resume().catch(() => undefined);
      if (monitorTokenRef.current !== token) {
        stream.getTracks().forEach((track) => track.stop());
        void context.close().catch(() => undefined);
        return;
      }
      const analyser = context.createAnalyser();
      analyser.fftSize = 1024;
      context.createMediaStreamSource(stream).connect(analyser);
      monitorStreamRef.current = stream;
      monitorContextRef.current = context;
      monitorAnalyserRef.current = analyser;
    } catch {
      if (monitorTokenRef.current === token) monitorRequestRef.current = false;
    }
  }, []);

  const resolveCurrentPlay = useCallback((result: PlayResult) => {
    const resolver = playResolverRef.current;
    playResolverRef.current = null;
    resolver?.(result);
  }, []);

  const stopSpeakingInternal = useCallback(() => {
    stopBargeInMonitor();
    playbackTokenRef.current += 1;
    resolveCurrentPlay("stopped");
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
    closeMonitor();
    setSpeaking(false);
    settle?.();
  }, [closeMonitor, resolveCurrentPlay, stopBargeInMonitor]);

  /** Vigia o microfone durante a fala da IA para detectar interrupção. */
  const armBargeInMonitor = useCallback(() => {
    stopBargeInMonitor();
    bargeInArmedRef.current = true;
    bargeInStartRef.current = performance.now();
    bargeInLoudRef.current = 0;
    const data = new Uint8Array(1024);
    const step = () => {
      bargeInRafRef.current = 0;
      if (!bargeInArmedRef.current) return;
      const analyser = micAnalyserRef.current ?? monitorAnalyserRef.current;
      if (!analyser) {
        if (bargeInEnabledRef.current) void ensureMonitor();
        bargeInRafRef.current = requestAnimationFrame(step);
        return;
      }
      const elapsed = performance.now() - bargeInStartRef.current;
      if (bargeInEnabledRef.current && elapsed > 350) {
        analyser.getByteTimeDomainData(data);
        let sum = 0;
        for (const sample of data) {
          const value = (sample - 128) / 128;
          sum += value * value;
        }
        const rms = Math.sqrt(sum / data.length);
        if (rms > 0.07) {
          bargeInLoudRef.current += 1;
        } else {
          bargeInLoudRef.current = Math.max(0, bargeInLoudRef.current - 1);
        }
        if (bargeInLoudRef.current >= 6) {
          bargeInArmedRef.current = false;
          bargeInLoudRef.current = 0;
          const callback = onBargeInRef.current;
          stopSpeakingInternal();
          callback?.();
          return;
        }
      }
      bargeInRafRef.current = requestAnimationFrame(step);
    };
    bargeInRafRef.current = requestAnimationFrame(step);
  }, [ensureMonitor, stopBargeInMonitor, stopSpeakingInternal]);

  const cleanupRecorder = useCallback(() => {
    stopBargeInMonitor();
    micAnalyserRef.current = null;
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
  }, [stopBargeInMonitor]);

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
    closeMonitor();
  }, [cleanupRecorder, closeMonitor]);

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
    closeMonitor();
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
        const analyser = context.createAnalyser();
        analyser.fftSize = 1024;
        micSource.connect(analyser);
        micSourceRef.current = micSource;
        micAnalyserRef.current = analyser;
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
  }, [cleanupRecorder, closeMonitor]);

  const playOneAudio = useCallback(
    (audio: PlaybackAudio, token: number): Promise<PlayResult> => {
      return new Promise<PlayResult>((resolve) => {
        let done = false;
        const finish = (result: PlayResult) => {
          if (done) return;
          done = true;
          if (playResolverRef.current === finish) playResolverRef.current = null;
          resolve(result);
        };
        if (playbackTokenRef.current !== token) {
          finish("stopped");
          return;
        }
        const base64 = audio.audio_base64;
        if (!base64) {
          finish("failed");
          return;
        }
        playResolverRef.current = finish;
        const context = audioCtxRef.current;
        const destination = destRef.current;
        if (context && destination && context.state !== "closed") {
          context
            .decodeAudioData(base64ToArrayBuffer(base64))
            .then((buffer) => {
              if (done) return;
              if (
                playbackTokenRef.current !== token ||
                !audioCtxRef.current ||
                !destRef.current
              ) {
                finish("stopped");
                return;
              }
              const liveContext = audioCtxRef.current;
              const source = liveContext.createBufferSource();
              source.buffer = buffer;
              source.connect(liveContext.destination);
              source.connect(destRef.current);
              sourceRef.current = source;
              source.onended = () => finish("played");
              source.start();
            })
            .catch(() => finish("failed"));
          return;
        }
        const element = new Audio(
          `data:${audio.content_type ?? "audio/mpeg"};base64,${base64}`,
        );
        elementRef.current = element;
        element.onended = () => finish("played");
        element.onerror = () => {
          elementRef.current = null;
          finish(playbackTokenRef.current === token ? "failed" : "stopped");
        };
        element.play().catch(() => {
          elementRef.current = null;
          finish(playbackTokenRef.current === token ? "failed" : "stopped");
        });
      });
    },
    [],
  );

  const speakBrowserVoice = useCallback(
    (text: string, language: string, token: number): Promise<PlayResult> => {
      return new Promise<PlayResult>((resolve) => {
        if (playbackTokenRef.current !== token) {
          resolve("stopped");
          return;
        }
        if (typeof window === "undefined" || !("speechSynthesis" in window)) {
          resolve("failed");
          return;
        }
        let done = false;
        const finish = (result: PlayResult) => {
          if (done) return;
          done = true;
          if (playResolverRef.current === finish) playResolverRef.current = null;
          resolve(result);
        };
        playResolverRef.current = finish;
        setUsingBrowserVoice(true);
        setSpeaking(true);
        window.speechSynthesis.cancel();
        const utterance = new SpeechSynthesisUtterance(text);
        utterance.lang = language;
        utterance.onend = () => finish("played");
        utterance.onerror = () => finish("failed");
        utteranceRef.current = utterance;
        window.speechSynthesis.speak(utterance);
      });
    },
    [],
  );

  const speak = useCallback(
    (text: string, audio: PlaybackAudio | null, language: string): Promise<void> => {
      stopSpeakingInternal();
      const token = playbackTokenRef.current;
      armBargeInMonitor();
      setSpeaking(true);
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
        void (async () => {
          let result: PlayResult = "failed";
          if (audio?.audio_base64) result = await playOneAudio(audio, token);
          if (playbackTokenRef.current !== token || result === "stopped") {
            settle();
            return;
          }
          if (result === "failed") {
            await speakBrowserVoice(text, language, token);
          }
          settle();
        })();
      });
    },
    [armBargeInMonitor, playOneAudio, speakBrowserVoice, stopSpeakingInternal],
  );

  const speakChunks = useCallback(
    (
      text: string,
      language: string,
      chunks: AsyncIterable<PlaybackAudio>,
    ): Promise<void> => {
      stopSpeakingInternal();
      const token = playbackTokenRef.current;
      armBargeInMonitor();
      setSpeaking(true);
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
        void (async () => {
          let playedAny = false;
          try {
            for await (const chunk of chunks) {
              if (playbackTokenRef.current !== token) {
                settle();
                return;
              }
              if (!chunk.audio_base64) continue;
              const result = await playOneAudio(chunk, token);
              if (playbackTokenRef.current !== token || result === "stopped") {
                settle();
                return;
              }
              if (result === "played") playedAny = true;
              else if (!playedAny) break;
            }
          } catch {
            // Stream interrompido: cai na voz do navegador se nada tocou.
          }
          if (playbackTokenRef.current !== token) {
            settle();
            return;
          }
          if (!playedAny) {
            await speakBrowserVoice(text, language, token);
          }
          settle();
        })();
      });
    },
    [armBargeInMonitor, playOneAudio, speakBrowserVoice, stopSpeakingInternal],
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
    speakChunks,
    stopSpeaking: stopSpeakingInternal,
  };
}
