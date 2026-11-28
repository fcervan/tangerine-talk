"use client";

/** Marcas dos provedores: monogramas próprios (sem logos de terceiros). */

type Props = { slug: string; size?: number };

const MARKS: Record<string, { letters: string; background: string; foreground: string }> = {
  anthropic: { letters: "A", background: "#F4E7DC", foreground: "#8A5A3B" },
  groq: { letters: "G", background: "#FFECE0", foreground: "#E64A00" },
  nvidia: { letters: "N", background: "#E6F4EA", foreground: "#2E7D32" },
  ollama_cloud: { letters: "OC", background: "#ECE9F7", foreground: "#5B4BB7" },
  ollama: { letters: "O", background: "#F1F1F3", foreground: "#5C5C5C" },
  openai: { letters: "OA", background: "#E8F2EE", foreground: "#1F6F54" },
  openrouter: { letters: "OR", background: "#E9EEF8", foreground: "#2F4E8C" },
  kokoro: { letters: "K", background: "#FBE7F1", foreground: "#A3326B" },
};

const FALLBACK = { letters: "?", background: "#F1F1F3", foreground: "#5C5C5C" };

export default function ProviderIcon({ slug, size = 28 }: Props) {
  const mark = MARKS[slug] ?? FALLBACK;
  return (
    <span
      aria-hidden
      className="inline-flex shrink-0 items-center justify-center rounded-lg font-bold"
      style={{
        width: size,
        height: size,
        background: mark.background,
        color: mark.foreground,
        fontSize: Math.round(size * 0.38),
        letterSpacing: "-0.02em",
      }}
    >
      {mark.letters}
    </span>
  );
}
