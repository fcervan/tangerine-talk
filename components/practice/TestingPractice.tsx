"use client";

import { useEffect, useRef, useState } from "react";

import { useI18n } from "@/components/LocaleProvider";
import { ArrowIcon } from "@/components/icons";
import TestingExercise from "@/components/lesson/TestingExercise";
import type { ExerciseResult } from "@/components/lesson/types";
import PracticeHeader from "@/components/practice/PracticeHeader";
import PracticeState from "@/components/practice/PracticeState";
import { useSkillSession } from "@/components/practice/useSkillSession";
import type { AttemptResult } from "@/lib/api";
import { instructionOf } from "@/lib/lesson";

import { useDashboard } from "../app/DashboardProvider";

/** Exercícios de teste da lição; a revisão SRS fica na outra aba de /cartas. */
export default function TestingPractice() {
  const { t, locale } = useI18n();
  const { reload } = useDashboard();
  const { session, exercise, position, total, status, submit, next, retry, replay } =
    useSkillSession("testing");
  const [saved, setSaved] = useState(false);
  const [saveFailed, setSaveFailed] = useState(false);
  const [result, setResult] = useState<AttemptResult | null>(null);
  const [imageFailed, setImageFailed] = useState(false);
  const [resetNonce, setResetNonce] = useState(0);
  const taskRef = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    taskRef.current?.focus();
  }, [exercise?.id]);

  useEffect(() => {
    setSaved(false);
    setSaveFailed(false);
    setResult(null);
    setImageFailed(false);
  }, [exercise?.id]);

  if (status !== "ready" || !exercise || !session) {
    return <PracticeState
      status={status === "ready" ? "loading" : status}
      onRetry={retry}
      session={session}
      onReplay={replay}
    />;
  }

  const task =
    instructionOf(exercise, session.items, session.target_language, locale, t) ??
    exercise.prompt;

  async function save(answer: ExerciseResult) {
    if (saved) return;
    setSaveFailed(false);
    try {
      const attempt = await submit(answer);
      if (!attempt) return;
      setResult(attempt);
      setSaved(true);
      reload();
    } catch {
      setSaveFailed(true);
      // O exercício reutilizado marca o gabarito antes do POST. Remontar em
      // caso de erro libera a resposta para um novo envio, em vez de deixar
      // a tela aparentando ter salvo uma tentativa perdida.
      setResetNonce((value) => value + 1);
    }
  }

  return (
    <div>
      <PracticeHeader
        eyebrow={t("practice.testing.eyebrow", { current: position, total })}
        title={t("practice.testing.title")}
        subtitle={t("practice.testing.subtitle")}
        value={total > 0 ? (position - 1) / total : 0}
        progressLabel={t("practice.exerciseOf", { current: position, total })}
        session={session}
        onReplay={replay}
      />

      <div className="card mx-auto max-w-3xl p-6 sm:p-8">
        <h2 ref={taskRef} tabIndex={-1} className="text-[20px] font-semibold leading-snug outline-none">
          {task}
        </h2>

        {exercise.type === "image_naming" && exercise.image_url && !imageFailed ? (
          <div className="mt-5 flex justify-center rounded-2xl bg-mist p-4">
            <img
              src={exercise.image_url}
              alt={t("practice.testing.imageAlt")}
              onError={() => setImageFailed(true)}
              className="h-44 w-44 object-contain"
            />
          </div>
        ) : null}

        <TestingExercise
          key={`${exercise.id}-${resetNonce}`}
          exercise={exercise}
          targetLanguage={session.target_language}
          onChecked={(answer) => void save(answer)}
        />

        <div aria-live="polite">
          {saveFailed ? (
            <p role="alert" className="mt-4 text-[13px] text-body">
              {t("practice.saveFailed")}
            </p>
          ) : null}
          {saved && result?.lesson_completed ? (
            <p className="mt-4 rounded-2xl bg-tangerine-soft p-4 text-[15px] font-semibold text-tangerine-darker">
              {t("practice.lessonCompleted", { xp: result.lesson_xp })}
            </p>
          ) : null}
        </div>

        {saved ? (
          <button
            type="button"
            onClick={next}
            className="mt-5 inline-flex items-center gap-2 rounded-pill bg-tangerine-dark px-5 py-2.5 text-[14px] font-semibold text-white shadow-cta focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
          >
            {t("practice.continue")}
            <ArrowIcon size={15} />
          </button>
        ) : null}
      </div>
    </div>
  );
}
