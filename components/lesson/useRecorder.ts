"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { apiFetch, jsonBody, type TutorSttResult } from "@/lib/api";

export type RecorderState = "idle" | "recording" | "processing";

export interface Recorder {
  state: RecorderState;
  /** Transcrição do que o aluno falou. */
  transcript: string;
  error: string | null;
  /** Começa a gravar (ou a ouvir, no fallback do navegador). */
  start: () => Promise<void>;
  /** Para e transcreve. */
  stop: () => Promise<void>;
  /** Limpa o estado para o próximo exercício. */
  reset: () => void;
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
export function useRecorder(language: string): Recorder {
  const [state, setState] = useState<RecorderState>("idle");
  const [transcript, setTranscript] = useState("");
  const [error, setError] = useState<string | null>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const chunksRef = useRef<BlobPart[]>([]);
  const recognitionRef = useRef<BrowserRecognition | null>(null);
  const browserTextRef = useRef("");

  const stopBrowserRecognition = useCallback(() => {
    const recognition = recognitionRef.current;
    recognitionRef.current = null;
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
    setError(null);
    setState("idle");
    browserTextRef.current = "";
  }, []);

  const startBrowserRecognition = useCallback(() => {
    const recognition = browserRecognition(language);
    if (!recognition) {
      setError("Reconhecimento de voz não disponível neste navegador.");
      setState("idle");
      return false;
    }
    recognition.lang = language;
    recognition.interimResults = false;
    recognition.continuous = false;
    recognition.onresult = (event: BrowserRecognitionEvent) => {
      const parts: string[] = [];
      for (let index = 0; index < event.results.length; index += 1) {
        const alternative = event.results[index][0];
        if (alternative?.transcript) parts.push(alternative.transcript);
      }
      browserTextRef.current = parts.join(" ");
    };
    recognition.onerror = () => {
      /* o texto parcial continua valendo */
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

  const stop = useCallback(async () => {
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

    const blob = new Blob(chunksRef.current, {
      type: recorder?.mimeType || "audio/webm",
    });
    chunksRef.current = [];

    if (blob.size === 0) await finishBrowserRecognition();
    else stopBrowserRecognition();

    // O navegador pode ter ouvido algo durante a gravação.
    const browserText = browserTextRef.current.trim();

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
  }, [language, stopBrowserRecognition, finishBrowserRecognition]);

  const start = useCallback(async () => {
    setError(null);
    setTranscript("");
    browserTextRef.current = "";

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
  }, [language, startBrowserRecognition]);

  useEffect(() => {
    return () => {
      stopBrowserRecognition();
      streamRef.current?.getTracks().forEach((track) => track.stop());
    };
  }, [stopBrowserRecognition]);

  return { state, transcript, error, start, stop, reset };
}
