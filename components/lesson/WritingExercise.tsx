"use client";

import { useMemo, useState } from "react";

import { apiFetch, jsonBody, type TutorCorrectionResult } from "@/lib/api";
import { shuffle, tilesOf } from "@/lib/lesson";
import { useI18n } from "../LocaleProvider";
import { FeedbackBox, TextField, useTextCheck } from "./parts";
import type { SkillExerciseProps } from "./types";

interface Tile {
  id: number;
  text: string;
}

/**
 * Exercício de escrita: montar a frase com blocos, completar a lacuna ou
 * traduzir.
 *
 * Com blocos, a resposta é montada na ordem — a interface embaralha as peças
 * para o aluno ler e remontar.
 */
export default function WritingExercise({
  exercise,
  onChecked,
}: SkillExerciseProps) {
  const { t } = useI18n();
  const [text, setText] = useState("");
  const [checked, setChecked] = useState(false);
  const [aiFeedback, setAiFeedback] = useState<string | null>(null);
  const [asking, setAsking] = useState(false);
  const checker = useTextCheck();

  const usesTiles = exercise.type === "sentence_tiles" || exercise.type === "order_words";
  const tiles = useMemo<Tile[]>(
    () =>
      tilesOf(exercise).map((value, index) => ({ id: index, text: value })),
    [exercise],
  );
  const [available, setAvailable] = useState<Tile[]>(() => shuffle(tiles));
  const [chosen, setChosen] = useState<Tile[]>([]);

  const answerText = usesTiles ? chosen.map((tile) => tile.text).join(" ") : text;

  function reset() {
    setChecked(false);
    setAiFeedback(null);
    checker.reset();
  }

  function pick(tile: Tile) {
    setAvailable((current) => current.filter((item) => item.id !== tile.id));
    setChosen((current) => [...current, tile]);
    reset();
  }

  function unpick(tile: Tile) {
    setChosen((current) => current.filter((item) => item.id !== tile.id));
    setAvailable((current) => [...current, tile]);
    reset();
  }

  async function check() {
    const result = await checker.check(exercise.answer, answerText);
    setChecked(true);
    onChecked({
      answer: answerText,
      correct: result ? result.correct : null,
      score: result ? (result.correct ? 100 : 0) : null,
      durationMs: 0,
    });
  }

  /** Feedback do modelo: só quando a comparação determinística não passou. */
  async function askAi() {
    setAsking(true);
    try {
      const result = await apiFetch<TutorCorrectionResult>("/tutor/correct", {
        method: "POST",
        body: jsonBody({
          expected: exercise.answer,
          answer: answerText.trim() || "(vazio)",
          context: exercise.prompt,
        }),
      });
      setAiFeedback(result.feedback || result.message);
    } catch {
      setAiFeedback(null);
    } finally {
      setAsking(false);
    }
  }

  return (
    <div className="mt-4">
      {usesTiles ? (
        <>
          <p className="text-xs font-semibold uppercase tracking-wide text-tangerine-dark">
            {t("lesson.yourSentence")}
          </p>
          <div
            aria-label={t("lesson.yourSentence")}
            className="mt-2 flex min-h-16 flex-wrap gap-2 rounded-2xl border border-dashed border-line bg-white p-3"
          >
            {chosen.length === 0 ? (
              <span className="text-sm text-body">{t("lesson.tapWordsBelow")}</span>
            ) : (
              chosen.map((tile) => (
                <button
                  key={tile.id}
                  type="button"
                  onClick={() => unpick(tile)}
                  className="rounded-xl border border-tangerine bg-tangerine-tint px-3 py-1.5 text-sm font-medium text-ink transition hover:bg-tangerine-tint/70 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
                >
                  {tile.text}
                </button>
              ))
            )}
          </div>

          <p className="mt-4 text-xs font-semibold uppercase tracking-wide text-tangerine-dark">
            {t("lesson.words")}
          </p>
          <div
            aria-label={t("lesson.words")}
            className="mt-2 flex flex-wrap gap-2"
          >
            {available.map((tile) => (
              <button
                key={tile.id}
                type="button"
                onClick={() => pick(tile)}
                className="rounded-xl border border-line bg-white px-3 py-1.5 text-sm font-medium text-body transition hover:border-tangerine focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
              >
                {tile.text}
              </button>
            ))}
          </div>
        </>
      ) : (
        <TextField
          value={text}
          onChange={(value) => {
            setText(value);
            reset();
          }}
          placeholder={t("lesson.typeYourAnswer")}
          disabled={checked}
        />
      )}

      <button
        type="button"
        onClick={() => void check()}
        disabled={checker.busy || !answerText.trim() || checked}
        className="mt-4 rounded-pill bg-tangerine px-5 py-2 text-sm font-semibold text-white transition hover:bg-tangerine-dark disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
      >
        {checker.busy ? t("lesson.checking") : t("lesson.check")}
      </button>

      {checker.error ? <FeedbackBox tone="error">{checker.error}</FeedbackBox> : null}

      {checked && checker.result ? (
        <>
          <FeedbackBox tone={checker.result.correct ? "ok" : "error"}>
            {checker.result.correct
              ? t("lesson.correct")
              : t("lesson.wrong", { expected: exercise.answer })}
          </FeedbackBox>
          {!checker.result.correct ? (
            <button
              type="button"
              onClick={() => void askAi()}
              disabled={asking}
              className="mt-2 rounded-pill border border-line px-4 py-2 text-xs font-medium text-body transition hover:border-tangerine disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
            >
              {asking ? t("lesson.thinking") : t("lesson.aiFeedback")}
            </button>
          ) : null}
          {aiFeedback ? <FeedbackBox tone="neutral">{aiFeedback}</FeedbackBox> : null}
        </>
      ) : null}
    </div>
  );
}
