"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { apiFetch, jsonBody, type TutorSttResult } from "@/lib/api";

export type RecorderState = "idle" | "recording" | "processing";

/** Como a gravação termina: clique manual ou silêncio detectado. */
export type RecorderMode = "push" | "hands-free";

export interface Recorder {
  state: RecorderState;
  /** Transcrição do que o aluno falou. */
  transcript: string;
  /** Texto provisório do reconhecimento do navegador durante a fala. */
  interim: string;
  error: string | null;
  /** Começa a gravar (ou a ouvir, no fallback do navegador). */
  start: () => Promise<void>;
  /** Para e transcreve. */
  stop: () => Promise<void>;
  /** Limpa o estado para o próximo exercício. */
  reset: () => void;
}

/**
 * Converte a gravação do navegador (webm/ogg) para WAV PCM mono 16 kHz.
 *
 * É o formato que os STT dedicados (Azure Speech) aceitam; se a decodificação
 * falhar, o áudio original segue para o provedor.
 */
async function blobToWav(blob: Blob): Promise<Blob | null> {
  try {
    const context = new AudioContext();
    const decoded = await context.decodeAudioData(await blob.arrayBuffer());
    await context.close();

    const rate = 16000;
    const length = Math.ceil(decoded.duration * rate);
    const source = decoded.getChannelData(0);
    const pcm = new Float32Array(length);
    for (let index = 0; index < length; index += 1) {
      const position = (index * decoded.sampleRate) / rate;
      const floor = Math.floor(position);
      const fraction = position - floor;
      const current = source[floor] ?? 0;
      const next = source[floor + 1] ?? current;
      pcm[index] = current + (next - current) * fraction;
    }

    const buffer = new ArrayBuffer(44 + pcm.length * 2);
    const view = new DataView(buffer);
    const write = (offset: number, text: string) => {
      for (let index = 0; index < text.length; index += 1) {
        view.setUint8(offset + index, text.charCodeAt(index));
      }
    };
    write(0, "RIFF");
    view.setUint32(4, 36 + pcm.length * 2, true);
    write(8, "WAVE");
    write(12, "fmt ");
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true);
    view.setUint16(22, 1, true);
    view.setUint32(24, rate, true);
    view.setUint32(28, rate * 2, true);
    view.setUint16(32, 2, true);
    view.setUint16(34, 16, true);
    write(36, "data");
    view.setUint32(40, pcm.length * 2, true);
    let offset = 44;
    for (const sample of pcm) {
      const clamped = Math.max(-1, Math.min(1, sample));
      view.setInt16(offset, clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff, true);
      offset += 2;
    }
    return new Blob([buffer], { type: "audio/wav" });
  } catch {
    return null;
  }
}

function blobToBase64(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const result = String(reader.result ?? "");
      resolve(result.includes(",") ? result.split(",")[1] : result);
    };
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(blob);
  });
}

/** Reconhecimento de voz do navegador (Chrome/Edge). */
interface BrowserRecognition {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  onresult: ((event: BrowserRecognitionEvent) => void) | null;
  onerror: (() => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

interface BrowserRecognitionAlternative {
  transcript?: string;
}

interface BrowserRecognitionResult {
  0: BrowserRecognitionAlternative;
  isFinal?: boolean;
}

interface BrowserRecognitionEvent {
  results: ArrayLike<BrowserRecognitionResult>;
}

interface BrowserRecognitionConstructor {
  new (): BrowserRecognition;
}

interface BrowserWindow extends Window {
  SpeechRecognition?: BrowserRecognitionConstructor;
  webkitSpeechRecognition?: BrowserRecognitionConstructor;
}

function browserRecognition(language: string): BrowserRecognition | null {
  if (typeof window === "undefined") return null;
  const scope = window as BrowserWindow;
  const Constructor = scope.SpeechRecognition ?? scope.webkitSpeechRecognition;
  return Constructor ? new Constructor() : null;
}

/**
 * Grava a fala do aluno e transcreve.
 *
 * Ordem: STT do provedor configurado (Groq, por exemplo) e, se não houver
 * rota ou a chamada falhar, o reconhecimento de voz do navegador.
 */
export function useRecorder(
  language: string,
  { mode = "push" }: { mode?: RecorderMode } = {},
): Recorder {
  const [state, setState] = useState<RecorderState>("idle");
  const [transcript, setTranscript] = useState("");
  const [interim, setInterim] = useState("");
  const [error, setError] = useState<string | null>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const chunksRef = useRef<BlobPart[]>([]);
  const recognitionRef = useRef<BrowserRecognition | null>(null);
  const browserTextRef = useRef("");
  const lastInterimRef = useRef("");
  // Detecção de fala no modo mãos livres (RMS do sinal do microfone).
  const vadRef = useRef<{
    context: AudioContext;
    raf: number;
    speechStarted: boolean;
    silenceSince: number;
  } | null>(null);
  const stopRef = useRef<(() => Promise<void>) | null>(null);

  const stopBrowserRecognition = useCallback(() => {
    const recognition = recognitionRef.current;
    recognitionRef.current = null;
    setInterim("");
    if (!recognition) return;
    try {
      recognition.stop();
    } catch {
      // já parado
    }
  }, []);

  const finishBrowserRecognition = useCallback(async () => {
    const recognition = recognitionRef.current;
    if (!recognition) return;
    // No fallback sem MediaRecorder, o resultado final costuma chegar no
    // evento disparado por stop(). Esperar o `onend` evita descartar uma fala
    // válida só porque o texto ainda não existia no início desta função.
    await new Promise<void>((resolve) => {
      let finished = false;
      const done = () => {
        if (finished) return;
        finished = true;
        resolve();
      };
      recognition.onend = done;
      try {
        recognition.stop();
      } catch {
        done();
      }
      window.setTimeout(done, 1500);
    });
    if (recognitionRef.current === recognition) recognitionRef.current = null;
  }, []);

  const reset = useCallback(() => {
    setTranscript("");
    setInterim("");
    setError(null);
    setState("idle");
    browserTextRef.current = "";
    lastInterimRef.current = "";
  }, []);

  const startBrowserRecognition = useCallback(() => {
    const recognition = browserRecognition(language);
    if (!recognition) {
      setError("Reconhecimento de voz não disponível neste navegador.");
      setState("idle");
      return false;
    }
    recognition.lang = language;
    recognition.interimResults = true;
    recognition.continuous = true;
    recognition.onresult = (event: BrowserRecognitionEvent) => {
      const finals: string[] = [];
      let draft = "";
      for (let index = 0; index < event.results.length; index += 1) {
        const result = event.results[index];
        const alternative = result[0];
        if (!alternative?.transcript) continue;
        if (result.isFinal) finals.push(alternative.transcript);
        else draft += `${draft ? " " : ""}${alternative.transcript}`;
      }
      if (finals.length > 0) browserTextRef.current = finals.join(" ");
      const trimmed = draft.trim();
      lastInterimRef.current = trimmed;
      setInterim(trimmed);
    };
    recognition.onerror = () => {
      /* o texto parcial continua valendo */
    };
    recognition.onend = () => {
      if (recognitionRef.current === recognition) setInterim("");
    };
    recognitionRef.current = recognition;
    try {
      recognition.start();
      return true;
    } catch {
      recognitionRef.current = null;
      return false;
    }
  }, [language]);

  const stopVad = useCallback(() => {
    const vad = vadRef.current;
    vadRef.current = null;
    if (!vad) return;
    cancelAnimationFrame(vad.raf);
    void vad.context.close().catch(() => undefined);
  }, []);

  /**
   * Mãos livres: começa a gravar no clique e para sozinho depois de ~1,2 s de
   * silêncio, desde que algo tenha sido dito. Só roda com stream real.
   */
  const startVad = useCallback(
    (stream: MediaStream) => {
      const scope = window as Window & { webkitAudioContext?: typeof AudioContext };
      const Context = globalThis.AudioContext ?? scope.webkitAudioContext;
      if (!Context) return;
      const context = new Context();
      const analyser = context.createAnalyser();
      analyser.fftSize = 1024;
      context.createMediaStreamSource(stream).connect(analyser);
      const data = new Uint8Array(analyser.fftSize);
      const vad = { context, raf: 0, speechStarted: false, silenceSince: 0 };
      vadRef.current = vad;

      const loop = () => {
        if (vadRef.current !== vad) return;
        analyser.getByteTimeDomainData(data);
        let sum = 0;
        for (const sample of data) {
          const value = (sample - 128) / 128;
          sum += value * value;
        }
        const rms = Math.sqrt(sum / data.length);
        const now = performance.now();
        if (rms > 0.03) {
          vad.speechStarted = true;
          vad.silenceSince = 0;
        } else if (vad.speechStarted) {
          if (vad.silenceSince === 0) vad.silenceSince = now;
          else if (now - vad.silenceSince > 1200) {
            void stopRef.current?.();
            return;
          }
        }
        vad.raf = requestAnimationFrame(loop);
      };
      vad.raf = requestAnimationFrame(loop);
    },
    [],
  );

  const stop = useCallback(async () => {
    stopVad();
    setState("processing");
    const recorder = recorderRef.current;
    recorderRef.current = null;

    if (recorder && recorder.state !== "inactive") {
      await new Promise<void>((resolve) => {
        recorder.onstop = () => resolve();
        try {
          recorder.stop();
        } catch {
          resolve();
        }
      });
    }

    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;

    const raw = new Blob(chunksRef.current, {
      type: recorder?.mimeType || "audio/webm",
    });
    chunksRef.current = [];
    // WAV 16 kHz é o formato aceito pelos STT dedicados; se falhar, envia o
    // original (os provedores compatíveis com OpenAI aceitam webm).
    const blob = (await blobToWav(raw)) ?? raw;

    if (blob.size === 0) await finishBrowserRecognition();
    else stopBrowserRecognition();

    // O navegador pode ter ouvido algo durante a gravação.
    setInterim("");
    const finalText = browserTextRef.current.trim();
    const interimText = lastInterimRef.current.trim();
    const browserText =
      finalText && interimText && !finalText.endsWith(interimText)
        ? `${finalText} ${interimText}`
        : finalText || interimText;

    if (blob.size > 0) {
      try {
        const audioBase64 = await blobToBase64(blob);
        const result = await apiFetch<TutorSttResult>("/tutor/stt", {
          method: "POST",
          body: jsonBody({
            audio_base64: audioBase64,
            content_type: blob.type,
            language,
          }),
        });
        if (result.ok && result.text.trim()) {
          setTranscript(result.text.trim());
          setState("idle");
          return;
        }
        setError(result.message || null);
      } catch {
        setError(null);
      }
    }

    if (browserText) {
      setTranscript(browserText);
      setState("idle");
      return;
    }

    setError(
      "Não foi possível transcrever o áudio. Verifique o microfone ou use o botão de digitar.",
    );
    setState("idle");
  }, [language, stopBrowserRecognition, finishBrowserRecognition, stopVad]);

  stopRef.current = stop;

  const start = useCallback(async () => {
    setError(null);
    setTranscript("");
    setInterim("");
    browserTextRef.current = "";
    lastInterimRef.current = "";

    const canRecord =
      typeof navigator !== "undefined" &&
      typeof navigator.mediaDevices?.getUserMedia === "function" &&
      typeof window !== "undefined" &&
      "MediaRecorder" in window;

    if (canRecord) {
      try {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        const recorder = new MediaRecorder(stream);
        chunksRef.current = [];
        recorder.ondataavailable = (event) => {
          if (event.data.size > 0) chunksRef.current.push(event.data);
        };
        recorder.onstop = () => {
          stream.getTracks().forEach((track) => track.stop());
        };
        streamRef.current = stream;
        recorderRef.current = recorder;
        recorder.start();
        if (mode === "hands-free") startVad(stream);
        // O navegador ouve junto: se o STT falhar, já temos o texto.
        startBrowserRecognition();
        setState("recording");
        return;
      } catch {
        // Sem permissão de microfone: segue pelo navegador.
      }
    }

    if (!startBrowserRecognition()) return;
    setState("recording");
  }, [language, startBrowserRecognition, mode, startVad]);

  useEffect(() => {
    return () => {
      stopBrowserRecognition();
      stopVad();
      streamRef.current?.getTracks().forEach((track) => track.stop());
    };
  }, [stopBrowserRecognition, stopVad]);

  return { state, transcript, interim, error, start, stop, reset };
}
