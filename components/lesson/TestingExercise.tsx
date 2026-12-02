"use client";

import { useMemo, useState } from "react";

import { pairsOf, shuffle } from "@/lib/lesson";
import { useI18n } from "../LocaleProvider";
import { ChoiceButtons, FeedbackBox, TextField, useTextCheck } from "./parts";
import type { SkillExerciseProps } from "./types";

/**
 * Exercícios de teste: múltipla escolha, quiz, flashcard, matching e
 * imagem.
 *
 * O `matching` liga pares: o aluno escolhe um item da coluna da esquerda e
 * depois o da direita.
 */
export default function TestingExercise({
  exercise,
  onChecked,
}: SkillExerciseProps) {
  const { t } = useI18n();
  const [answer, setAnswer] = useState("");
  const [checked, setChecked] = useState(false);
  const [revealed, setRevealed] = useState(false);
  const checker = useTextCheck();

  const pairs = useMemo(() => pairsOf(exercise), [exercise]);
  const isMatching = exercise.type === "matching" && pairs.length >= 2;
  const hasOptions = !isMatching && Boolean(exercise.options && exercise.options.length > 0);
  // Só o flashcard revela a resposta: nos outros tipos isso entregaria a nota.
  const canReveal = exercise.type === "flashcard";

  /* ---------------------------------------------------------------- matching */
  const lefts = useMemo(() => shuffle(pairs.map((pair) => pair.left)), [pairs]);
  const rights = useMemo(() => shuffle(pairs.map((pair) => pair.right)), [pairs]);
  const [links, setLinks] = useState<Record<string, string>>({});
  const [selectedLeft, setSelectedLeft] = useState<string | null>(null);

  function linkLeft(value: string) {
    setSelectedLeft((current) => (current === value ? null : value));
  }

  function linkRight(value: string) {
    setLinks((current) => {
      const next = { ...current };
      // A direita já ligada volta para a lista.
      for (const [left, right] of Object.entries(next)) {
        if (right === value) delete next[left];
      }
      if (selectedLeft) next[selectedLeft] = value;
      return next;
    });
    setSelectedLeft(null);
    setChecked(false);
    checker.reset();
  }

  function checkMatching() {
    const total = pairs.length;
    const hits = pairs.filter((pair) => links[pair.left] === pair.right).length;
    const score = total ? Math.round((hits / total) * 100) : 0;
    setChecked(true);
    onChecked({
      answer: pairs
        .map((pair) => `${pair.left}=${links[pair.left] ?? "?"}`)
        .join(", "),
      correct: hits === total,
      score,
      durationMs: 0,
    });
  }

  /* ------------------------------------------------------------- alternativas */
  async function checkText() {
    const result = await checker.check(exercise.answer, answer);
    setChecked(true);
    onChecked({
      answer,
      correct: result ? result.correct : null,
      score: result ? (result.correct ? 100 : 0) : null,
      durationMs: 0,
    });
  }

  if (isMatching) {
    const hits = pairs.filter((pair) => links[pair.left] === pair.right).length;
    return (
      <div className="mt-4">
        <p className="text-xs font-semibold uppercase tracking-wide text-tangerine-dark">
          {t("lesson.tapLeftThenRight")}
        </p>
        <div className="mt-2 grid gap-3 sm:grid-cols-2">
          <div className="space-y-2">
            {lefts.map((left) => (
              <button
                key={left}
                type="button"
                onClick={() => linkLeft(left)}
                aria-pressed={selectedLeft === left}
                className={`w-full rounded-xl border px-3 py-2 text-left text-sm transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine ${
                  selectedLeft === left
                    ? "border-tangerine bg-tangerine-tint text-ink"
                    : links[left]
                      ? "border-emerald-300 bg-emerald-50 text-emerald-800"
                      : "border-line bg-white text-body hover:border-tangerine"
                }`}
              >
                {left}
              </button>
            ))}
          </div>
          <div className="space-y-2">
            {rights.map((right) => {
              const linkedLeft = Object.keys(links).find(
                (left) => links[left] === right,
              );
              return (
                <button
                  key={right}
                  type="button"
                  onClick={() => linkRight(right)}
                  className={`w-full rounded-xl border px-3 py-2 text-left text-sm transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine ${
                    linkedLeft
                      ? "border-emerald-300 bg-emerald-50 text-emerald-800"
                      : "border-line bg-white text-body hover:border-tangerine"
                  }`}
                >
                  {right}
                </button>
              );
            })}
          </div>
        </div>

        <button
          type="button"
          onClick={checkMatching}
          disabled={Object.keys(links).length === 0}
          className="mt-4 rounded-pill bg-tangerine px-5 py-2 text-sm font-semibold text-white transition hover:bg-tangerine-dark disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
        >
          {t("lesson.check")}
        </button>

        {checked ? (
          <FeedbackBox tone={hits === pairs.length ? "ok" : "error"}>
            {hits === pairs.length
              ? t("lesson.correct")
              : t("lesson.matchingHits", { hits, total: pairs.length })}
          </FeedbackBox>
        ) : null}

        {checked ? (
          <ul className="mt-3 space-y-1 text-xs text-body">
            {pairs.map((pair) => (
              <li key={pair.left}>
                {links[pair.left] === pair.right ? "✓" : "✗"} {pair.left} → {pair.right}
              </li>
            ))}
          </ul>
        ) : null}
      </div>
    );
  }

  return (
    <div className="mt-4">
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
        <>
          <TextField
            value={answer}
            onChange={(value) => {
              setAnswer(value);
              setChecked(false);
              checker.reset();
            }}
            placeholder={t("lesson.typeYourAnswer")}
            disabled={checked || revealed}
          />
          {canReveal && !revealed ? (
            <button
              type="button"
              onClick={() => setRevealed(true)}
              className="mt-2 rounded-pill border border-line px-4 py-2 text-xs font-medium text-body transition hover:border-tangerine focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
            >
              {t("lesson.showAnswer")}
            </button>
          ) : null}
          {canReveal && revealed ? (
            <p className="mt-3 rounded-xl bg-mist px-4 py-3 text-sm text-body">
              <span className="font-semibold uppercase tracking-wide text-tangerine-dark">
                {t("lesson.answer")}
              </span>{" "}
              {exercise.answer}
            </p>
          ) : null}
        </>
      )}

      <button
        type="button"
        onClick={() => void checkText()}
        disabled={checker.busy || !answer.trim() || checked}
        className="mt-4 rounded-pill bg-tangerine px-5 py-2 text-sm font-semibold text-white transition hover:bg-tangerine-dark disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
      >
        {checker.busy ? t("lesson.checking") : t("lesson.check")}
      </button>

      {checker.error ? <FeedbackBox tone="error">{checker.error}</FeedbackBox> : null}

      {checked && checker.result ? (
        <FeedbackBox tone={checker.result.correct ? "ok" : "error"}>
          {checker.result.correct
            ? t("lesson.correct")
            : t("lesson.wrong", { expected: exercise.answer })}
        </FeedbackBox>
      ) : null}
    </div>
  );
}
