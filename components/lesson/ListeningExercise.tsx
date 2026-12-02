"use client";

import { useState } from "react";

import { audioTextOf } from "@/lib/lesson";
import { useI18n } from "../LocaleProvider";
import AudioPlayButton from "./AudioPlayButton";
import { ChoiceButtons, FeedbackBox, TextField, useTextCheck } from "./parts";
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
  const [checked, setChecked] = useState(false);
  const checker = useTextCheck();

  const hasOptions = Boolean(exercise.options && exercise.options.length > 0);
  const transcript = audioTextOf(exercise);

  async function check() {
    const result = await checker.check(exercise.answer, answer);
    setChecked(true);
    onChecked({
      answer,
      correct: result ? result.correct : null,
      score: result ? (result.correct ? 100 : 0) : null,
      durationMs: 0,
    });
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
            setChecked(false);
            checker.reset();
          }}
          disabled={checked}
        />
      ) : (
        <TextField
          value={answer}
          onChange={(value) => {
            setAnswer(value);
            setChecked(false);
            checker.reset();
          }}
          placeholder={t("lesson.typeWhatYouHeard")}
          disabled={checked}
        />
      )}

      <button
        type="button"
        onClick={() => void check()}
        disabled={checker.busy || !answer.trim() || checked}
        className="mt-4 rounded-pill bg-tangerine px-5 py-2 text-sm font-semibold text-white transition hover:bg-tangerine-dark disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
      >
        {checker.busy ? t("lesson.checking") : t("lesson.check")}
      </button>

      {checker.error ? <FeedbackBox tone="error">{checker.error}</FeedbackBox> : null}

      {checked && checker.result ? (
        <FeedbackBox tone={checker.result.correct ? "ok" : "error"}>
          {checker.result.correct ? t("lesson.correct") : t("lesson.wrong", { expected: exercise.answer })}
        </FeedbackBox>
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
