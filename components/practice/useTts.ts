"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { apiFetch, jsonBody, type TutorTtsResult } from "@/lib/api";
import { spokenTextForTts } from "@/lib/speech";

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
  const requestRef = useRef(0);
  const [playing, setPlaying] = useState(false);
  const [duration, setDuration] = useState(0);

  const stop = useCallback(() => {
    requestRef.current += 1;
    if (audioRef.current) {
      audioRef.current.pause();
      audioRef.current = null;
    }
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
    setPlaying(false);
    setDuration(0);
  }, []);

  useEffect(() => stop, [stop]);

  const speakWithBrowser = useCallback(
    (text: string, rate: number): boolean => {
      if (typeof window === "undefined" || !("speechSynthesis" in window)) return false;
      window.speechSynthesis.cancel();
      const spoken = spokenTextForTts(text);
      const utterance = new SpeechSynthesisUtterance(spoken);
      utterance.lang = language;
      utterance.rate = rate;
      utterance.onend = () => setPlaying(false);
      utterance.onerror = () => setPlaying(false);
      // Estimativa: ~2,5 palavras por segundo.
      setDuration(Math.max(2, Math.round(spoken.split(/\s+/).length / 2.5)));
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
      const request = requestRef.current;
      try {
        const result = await apiFetch<TutorTtsResult>("/tutor/tts", {
          method: "POST",
          body: jsonBody({ text, language: lang }),
        });
        // A resposta de um exercício antigo não pode começar a tocar depois
        // que o aluno trocou de exercício ou pediu outra reprodução.
        if (request !== requestRef.current) return;
        if (result.ok && result.audio_base64) {
          const source = `data:${result.content_type ?? "audio/mpeg"};base64,${result.audio_base64}`;
          const audio = new Audio(source);
          audio.playbackRate = rate;
          audio.onloadedmetadata = () => {
            if (request !== requestRef.current) return;
            const seconds = Number.isFinite(audio.duration) ? audio.duration : 0;
            if (seconds > 0) setDuration(Math.round(seconds / rate));
          };
          audio.onended = () => {
            if (request !== requestRef.current) return;
            setPlaying(false);
            audioRef.current = null;
          };
          audioRef.current = audio;
          await audio.play();
          if (request !== requestRef.current) {
            audio.pause();
            return;
          }
          setPlaying(true);
          return;
        }
        speakWithBrowser(text, rate);
      } catch {
        if (request === requestRef.current) speakWithBrowser(text, rate);
      }
    },
    [stop, speakWithBrowser],
  );

  return { playing, duration, play, stop };
}
