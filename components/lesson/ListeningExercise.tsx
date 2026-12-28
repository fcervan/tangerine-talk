"use client";

import { useState } from "react";

import type { AttemptResult } from "@/lib/api";
import { audioTextOf } from "@/lib/lesson";
import { useI18n } from "../LocaleProvider";
import AudioPlayButton from "./AudioPlayButton";
import { ChoiceButtons, FeedbackBox, TextField } from "./parts";
import type { SkillExerciseProps } from "./types";

/**
 * Exercício de escuta: o aluno ouve a frase e responde.
 *
 * Com alternativas, a escolha é conferida contra a resposta; sem alternativas
 * (ditado), o texto digitado é comparado de forma tolerante.
 */
export default function ListeningExercise({
  exercise,
  targetLanguage,
  onChecked,
}: SkillExerciseProps) {
  const { t } = useI18n();
  const [answer, setAnswer] = useState("");
  const [result, setResult] = useState<AttemptResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);

  const hasOptions = Boolean(exercise.options && exercise.options.length > 0);
  const transcript = audioTextOf(exercise);
  const checked = result !== null;

  async function check() {
    setBusy(true);
    setError(false);
    try {
      const attempt = await onChecked({ answer, durationMs: 0 });
      if (!attempt) {
        setError(true);
        return;
      }
      setResult(attempt);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mt-4">
      <AudioPlayButton
        text={transcript}
        language={targetLanguage}
        label={t("lesson.listen")}
        variant="primary"
      />

      {hasOptions ? (
        <ChoiceButtons
          options={exercise.options ?? []}
          value={answer}
          onChange={(option) => {
            setAnswer(option);
            setResult(null);
          }}
          disabled={checked}
        />
      ) : (
        <TextField
          value={answer}
          onChange={(value) => {
            setAnswer(value);
            setResult(null);
          }}
          placeholder={t("lesson.typeWhatYouHeard")}
          disabled={checked}
        />
      )}

      <button
        type="button"
        onClick={() => void check()}
        disabled={busy || !answer.trim() || checked}
        className="mt-4 rounded-pill bg-tangerine px-5 py-2 text-sm font-semibold text-white transition hover:bg-tangerine-dark disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
      >
        {busy ? t("lesson.checking") : t("lesson.check")}
      </button>

      {error ? <FeedbackBox tone="error">{t("practice.saveFailed")}</FeedbackBox> : null}

      {result ? (
        <FeedbackBox tone={result.correct ? "ok" : "error"}>
          {result.correct
            ? t("lesson.correct")
            : result.feedback || t("lesson.wrong", { expected: result.expected || exercise.answer })}
        </FeedbackBox>
      ) : null}
      {result?.degraded ? (
        <p className="mt-2 text-xs text-body">{t("lesson.gradingLocal")}</p>
      ) : null}

      {checked ? (
        <p className="mt-3 text-xs text-body">
          <span className="font-semibold uppercase tracking-wide text-tangerine-dark">
            {t("lesson.transcript")}
          </span>{" "}
          {transcript}
        </p>
      ) : null}
    </div>
  );
}
