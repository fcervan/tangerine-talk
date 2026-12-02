"use client";

import { useCallback, useState } from "react";

import { apiFetch, jsonBody, type TextScore } from "@/lib/api";

/* Peças de interface compartilhadas pelos exercícios por habilidade. */

export function ChoiceButtons({
  options,
  value,
  onChange,
  disabled,
}: {
  options: string[];
  value: string;
  onChange: (option: string) => void;
  disabled?: boolean;
}) {
  return (
    <div className="mt-4 grid gap-2 sm:grid-cols-2">
      {options.map((option, index) => (
        <button
          key={`${option}-${index}`}
          type="button"
          onClick={() => onChange(option)}
          disabled={disabled}
          aria-pressed={value === option}
          className={`rounded-2xl border px-4 py-3 text-sm transition disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine ${
            value === option
              ? "border-tangerine bg-tangerine-tint text-ink"
              : "border-line bg-white text-body hover:border-tangerine"
          }`}
        >
          {option}
        </button>
      ))}
    </div>
  );
}

export function TextField({
  value,
  onChange,
  placeholder,
  rows = 3,
  disabled,
}: {
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
  rows?: number;
  disabled?: boolean;
}) {
  return (
    <textarea
      value={value}
      onChange={(event) => onChange(event.target.value)}
      rows={rows}
      disabled={disabled}
      aria-label={placeholder}
      className="mt-4 w-full rounded-2xl border border-line bg-white px-4 py-3 text-sm text-ink focus:border-tangerine focus:outline-none disabled:opacity-60"
      placeholder={placeholder}
    />
  );
}

export function FeedbackBox({
  tone,
  children,
}: {
  tone: "ok" | "error" | "neutral";
  children: React.ReactNode;
}) {
  const styles = {
    ok: "bg-emerald-50 text-emerald-700",
    error: "bg-red-50 text-red-700",
    neutral: "bg-mist text-body",
  } as const;
  return (
    <p
      role="status"
      aria-live="polite"
      className={`mt-4 rounded-xl px-4 py-3 text-sm ${styles[tone]}`}
    >
      {children}
    </p>
  );
}

export function ScoreBadge({ score }: { score: number }) {
  const tone =
    score >= 80
      ? "bg-emerald-50 text-emerald-700"
      : score >= 50
        ? "bg-amber-50 text-amber-700"
        : "bg-red-50 text-red-700";
  return (
    <span className={`rounded-pill px-3 py-1 text-xs font-semibold ${tone}`}>{score}%</span>
  );
}

/**
 * Compara a resposta do aluno com a esperada, sem chamar o modelo.
 *
 * A tolerância (acentos, pontuação, caixa) é a mesma do backend.
 */
export function useTextCheck() {
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<TextScore | null>(null);
  const [error, setError] = useState<string | null>(null);

  const check = useCallback(async (expected: string, answer: string) => {
    if (!answer.trim()) return null;
    setBusy(true);
    setError(null);
    try {
      const score = await apiFetch<TextScore>("/tutor/score/text", {
        method: "POST",
        body: jsonBody({ expected, answer }),
      });
      setResult(score);
      return score;
    } catch {
      setError("Não foi possível verificar agora. Tente de novo.");
      return null;
    } finally {
      setBusy(false);
    }
  }, []);

  const reset = useCallback(() => {
    setResult(null);
    setError(null);
  }, []);

  return { busy, result, error, check, reset };
}
