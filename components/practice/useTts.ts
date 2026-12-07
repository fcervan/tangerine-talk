"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { apiFetch, jsonBody, type TutorTtsResult } from "@/lib/api";

interface TtsValue {
  playing: boolean;
  /** Duração do áudio em segundos (0 quando ainda não sabemos). */
  duration: number;
  play: (text: string, language: string, rate?: number) => Promise<void>;
  stop: () => void;
}

/**
 * Toca o texto com a voz do provedor e cai na voz do navegador quando não há
 * rota de TTS. O `rate` é o "mais devagar" (0.7) da escuta.
 */
export function useTts(language: string): TtsValue {
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const [playing, setPlaying] = useState(false);
  const [duration, setDuration] = useState(0);

  const stop = useCallback(() => {
    if (audioRef.current) {
      audioRef.current.pause();
      audioRef.current = null;
    }
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
    setPlaying(false);
  }, []);

  useEffect(() => stop, [stop]);

  const speakWithBrowser = useCallback(
    (text: string, rate: number): boolean => {
      if (typeof window === "undefined" || !("speechSynthesis" in window)) return false;
      window.speechSynthesis.cancel();
      const utterance = new SpeechSynthesisUtterance(text);
      utterance.lang = language;
      utterance.rate = rate;
      utterance.onend = () => setPlaying(false);
      utterance.onerror = () => setPlaying(false);
      // Estimativa: ~2,5 palavras por segundo.
      setDuration(Math.max(2, Math.round(text.split(/\s+/).length / 2.5)));
      window.speechSynthesis.speak(utterance);
      setPlaying(true);
      return true;
    },
    [language],
  );

  const play = useCallback(
    async (text: string, lang: string, rate = 1) => {
      if (!text.trim()) return;
      stop();
      try {
        const result = await apiFetch<TutorTtsResult>("/tutor/tts", {
          method: "POST",
          body: jsonBody({ text, language: lang }),
        });
        if (result.ok && result.audio_base64) {
          const source = `data:${result.content_type ?? "audio/mpeg"};base64,${result.audio_base64}`;
          const audio = new Audio(source);
          audio.playbackRate = rate;
          audio.onloadedmetadata = () => {
            const seconds = Number.isFinite(audio.duration) ? audio.duration : 0;
            if (seconds > 0) setDuration(Math.round(seconds / rate));
          };
          audio.onended = () => {
            setPlaying(false);
            audioRef.current = null;
          };
          audioRef.current = audio;
          await audio.play();
          setPlaying(true);
          return;
        }
        speakWithBrowser(text, rate);
      } catch {
        speakWithBrowser(text, rate);
      }
    },
    [stop, speakWithBrowser],
  );

  return { playing, duration, play, stop };
}
