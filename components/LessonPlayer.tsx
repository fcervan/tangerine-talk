"use client";

import { useCallback, useEffect, useMemo, useState } from "react";

import {
  apiFetch,
  jsonBody,
  type AttemptResult,
  type CompleteResult,
  type CurriculumExercise,
  type CurriculumLessonDetail,
  type TutorChatResult,
} from "@/lib/api";
import { instructionOf, skillOf, type ExerciseSkill } from "@/lib/lesson";
import { useI18n } from "./LocaleProvider";
import ListeningExercise from "./lesson/ListeningExercise";
import SpeakingExercise from "./lesson/SpeakingExercise";
import TestingExercise from "./lesson/TestingExercise";
import WritingExercise from "./lesson/WritingExercise";
import type { ExerciseResult } from "./lesson/types";

interface Props {
  lessonId: string;
}

interface Attempt {
  correct: boolean | null;
  score: number | null;
}

const SKILL_LABEL: Record<ExerciseSkill, "lesson.skillSpeaking" | "lesson.skillListening" | "lesson.skillWriting" | "lesson.skillTesting"> = {
  speaking: "lesson.skillSpeaking",
  listening: "lesson.skillListening",
  writing: "lesson.skillWriting",
  testing: "lesson.skillTesting",
};

export default function LessonPlayer({ lessonId }: Props) {
  const { t, locale } = useI18n();
  const [lesson, setLesson] = useState<CurriculumLessonDetail | null>(null);
  const [index, setIndex] = useState(0);
  const [attempts, setAttempts] = useState<Record<string, Attempt>>({});
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const [imageFailed, setImageFailed] = useState(false);

  useEffect(() => {
    let active = true;
    apiFetch<CurriculumLessonDetail>(`/curriculum/lessons/${lessonId}`)
      .then((data) => {
        if (active) setLesson(data);
      })
      .catch(() => {
        if (active) setError(true);
      });
    return () => {
      active = false;
    };
  }, [lessonId]);

  /* Exercício de imagem sem imagem possível (nem estática, nem provedor)
     fica de fora: a lição continua íntegra. */
  const exercises = useMemo(
    () =>
      (lesson?.exercises ?? []).filter(
        (item) => item.type !== "image_naming" || item.image_available,
      ),
    [lesson],
  );

  const exercise = exercises[index] ?? null;
  const total = exercises.length;
  const isLast = index >= total - 1;
  const skill = exercise ? skillOf(exercise) : null;
  const isImageExercise = exercise?.type === "image_naming";
  const checked = exercise ? Boolean(attempts[exercise.id]) : false;

  /** Enunciado no idioma da interface (instrução composta ou `prompt` pronto). */
  const promptOf = (item: CurriculumExercise) => {
    if (item.type === "image_naming") return t("curriculum.imagePrompt");
    const composed = instructionOf(
      item,
      lesson?.items ?? [],
      lesson?.target_language ?? "",
      locale,
      t,
    );
    return composed ?? item.prompt;
  };

  /* Imagem que falhou ao carregar (provedor fora do ar): o exercício segue,
     mas sem figura. */
  useEffect(() => {
    setImageFailed(false);
  }, [exercise?.id, exercise?.image_url]);

  /** Registra a tentativa: alimenta o progresso por habilidade e as missões. */
  const record = useCallback(
    async (exerciseId: string, result: ExerciseResult) => {
      setAttempts((current) => ({
        ...current,
        [exerciseId]: { correct: result.correct, score: result.score },
      }));
      try {
        await apiFetch<AttemptResult>(
          `/curriculum/exercises/${exerciseId}/attempt`,
          {
            method: "POST",
            body: jsonBody({
              answer: result.answer.slice(0, 1000),
              correct: result.correct,
              score: result.score,
              duration_ms: result.durationMs,
              skill: skillOf(
                exercises.find((item) => item.id === exerciseId) ?? exercises[0],
              ),
            }),
          },
        );
      } catch {
        // Falhou o registro: o aluno continua estudando.
      }
    },
    [exercises],
  );

  async function hint() {
    if (!exercise) return;
    setBusy(true);
    try {
      const result = await apiFetch<TutorChatResult>("/tutor/chat", {
        method: "POST",
        body: jsonBody({
          task: "feedback",
          messages: [
            {
              role: "system",
              content:
                "Você é um tutor de idiomas. Dê uma dica curta, sem revelar a resposta, no idioma da interface.",
            },
            {
              role: "user",
              content: `Exercício: ${promptOf(exercise)}\nResposta esperada (não revele): ${exercise.answer}`,
            },
          ],
        }),
      });
      setNotice(result.content || result.message);
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }

  async function finish() {
    if (!lesson) return;
    setBusy(true);
    try {
      const result = await apiFetch<CompleteResult>(
        `/curriculum/lessons/${lesson.id}/complete`,
        { method: "POST", body: jsonBody({}) },
      );
      setNotice(
        result.status === "completed"
          ? t("curriculum.completedNotice", { xp: result.xp_earned })
          : t("curriculum.alreadyCompleted"),
      );
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }

  function next() {
    setNotice(null);
    setIndex((value) => value + 1);
  }

  if (error && !lesson) {
    return <p className="text-sm text-red-700">{t("curriculum.error")}</p>;
  }
  if (!lesson) {
    return <p className="text-sm text-body">{t("common.loading")}</p>;
  }

  const done = Object.keys(attempts).length;
  const progress = total ? Math.round((done / total) * 100) : 0;

  return (
    <div className="space-y-6">
      <header>
        <p className="eyebrow">Tangerine Talk</p>
        <h1 className="h2 mt-2">{lesson.title}</h1>
        <div className="mt-3 h-1.5 w-full overflow-hidden rounded-full bg-line">
          <div
            className="h-full rounded-full bg-tangerine transition-all"
            style={{ width: `${progress}%` }}
          />
        </div>
        <p className="mt-2 text-sm text-body">
          {t("lesson.exerciseOf", { current: Math.min(index + 1, total), total })}
        </p>
      </header>

      {exercise && (
        <section className="card p-5 sm:p-6">
          <div className="flex flex-wrap items-center gap-2">
            {skill ? (
              <span className="rounded-pill bg-tangerine-tint px-3 py-1 text-[11px] font-semibold uppercase tracking-wide text-tangerine-dark">
                {t(SKILL_LABEL[skill])}
              </span>
            ) : null}
            <span className="text-[11px] font-semibold uppercase tracking-wide text-body">
              {isImageExercise ? t("curriculum.imageType") : exercise.type}
            </span>
          </div>

          {isImageExercise && exercise.image_url && !imageFailed && (
            <figure className="mt-3">
              <img
                src={exercise.image_url}
                alt={t("curriculum.imageAlt")}
                width={512}
                height={512}
                onError={() => setImageFailed(true)}
                className="w-full max-w-sm rounded-2xl border border-line bg-white object-cover"
              />
            </figure>
          )}
          {isImageExercise && imageFailed && (
            <p className="mt-3 rounded-xl bg-mist px-4 py-3 text-xs text-body">
              {t("curriculum.imageUnavailable")}
            </p>
          )}

          <p className="mt-2 text-lg font-medium text-ink">
            {promptOf(exercise)}
          </p>

          {exercise.explanation && checked ? (
            <p className="mt-2 text-sm text-body">{exercise.explanation}</p>
          ) : null}

          {skill === "speaking" ? (
            <SpeakingExercise
              key={exercise.id}
              exercise={exercise}
              targetLanguage={lesson.target_language}
              onChecked={(result) => void record(exercise.id, result)}
            />
          ) : skill === "listening" ? (
            <ListeningExercise
              key={exercise.id}
              exercise={exercise}
              targetLanguage={lesson.target_language}
              onChecked={(result) => void record(exercise.id, result)}
            />
          ) : skill === "writing" ? (
            <WritingExercise
              key={exercise.id}
              exercise={exercise}
              targetLanguage={lesson.target_language}
              onChecked={(result) => void record(exercise.id, result)}
            />
          ) : (
            <TestingExercise
              key={exercise.id}
              exercise={exercise}
              targetLanguage={lesson.target_language}
              onChecked={(result) => void record(exercise.id, result)}
            />
          )}
        </section>
      )}

      <div className="flex flex-wrap items-center gap-2">
        {!isLast ? (
          <button
            type="button"
            onClick={next}
            disabled={!checked}
            className="rounded-pill bg-tangerine px-5 py-2 text-sm font-semibold text-white transition hover:bg-tangerine-dark disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
          >
            {t("lesson.next")}
          </button>
        ) : (
          <button
            type="button"
            onClick={() => void finish()}
            disabled={busy}
            className="rounded-pill bg-tangerine px-5 py-2 text-sm font-semibold text-white transition hover:bg-tangerine-dark disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
          >
            {busy ? t("curriculum.completing") : t("curriculum.complete")}
          </button>
        )}
        <button
          type="button"
          onClick={() => void hint()}
          disabled={busy}
          className="rounded-pill border border-line px-4 py-2 text-xs font-medium text-body transition hover:border-tangerine disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
        >
          💡 {t("lesson.hint")}
        </button>
        <a
          href="/curriculum"
          className="rounded-pill border border-line px-5 py-2 text-sm font-medium text-body transition hover:border-tangerine focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
        >
          {t("lesson.backToPath")}
        </a>
      </div>

      {notice ? (
        <p role="status" className="rounded-xl bg-mist px-4 py-3 text-sm text-body">
          {notice}
        </p>
      ) : null}
    </div>
  );
}
