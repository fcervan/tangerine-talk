"use client";

import { useState } from "react";

import { apiFetch, jsonBody, type TutorTtsResult } from "@/lib/api";
import { spokenTextForTts } from "@/lib/speech";

interface Props {
  text: string;
  language: string;
  label: string;
  /** Estilo do botão: `primary` (grande) ou `ghost` (discreto). */
  variant?: "primary" | "ghost";
}

/** Voz do provedor configurado; se falhar, usa a voz do navegador. */
export default function AudioPlayButton({
  text,
  language,
  label,
  variant = "ghost",
}: Props) {
  const [busy, setBusy] = useState(false);

  function speakWithBrowser(content: string) {
    if (typeof window === "undefined" || !("speechSynthesis" in window)) return false;
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(spokenTextForTts(content));
    utterance.lang = language;
    window.speechSynthesis.speak(utterance);
    return true;
  }

  async function play() {
    if (!text.trim() || busy) return;
    setBusy(true);
    try {
      const result = await apiFetch<TutorTtsResult>("/tutor/tts", {
        method: "POST",
        body: jsonBody({ text, language }),
      });
      if (result.ok && result.audio_base64) {
        const source = `data:${result.content_type ?? "audio/mpeg"};base64,${result.audio_base64}`;
        const audio = new Audio(source);
        await audio.play();
        return;
      }
      // Sem rota de TTS: a voz do navegador cobre.
      speakWithBrowser(text);
    } catch {
      speakWithBrowser(text);
    } finally {
      setBusy(false);
    }
  }

  const base =
    variant === "primary"
      ? "rounded-2xl bg-tangerine px-6 py-4 text-base font-semibold text-white transition hover:bg-tangerine-dark disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
      : "rounded-pill border border-line px-4 py-2 text-xs font-medium text-body transition hover:border-tangerine focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine disabled:opacity-60";

  return (
    <button type="button" onClick={() => void play()} disabled={busy} className={base}>
      {busy ? "🔊 …" : label}
    </button>
  );
}
