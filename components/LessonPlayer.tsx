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
import ExerciseSummary from "./practice/ExerciseSummary";
import PracticeHeader from "./practice/PracticeHeader";
import { ListeningCard as ListeningExerciseCard } from "./practice/ListeningPractice";
import { SpeakingCard as SpeakingExerciseCard } from "./practice/SpeakingPractice";
import { TestingCard } from "./practice/TestingPractice";
import { WritingCard } from "./practice/WritingPractice";
import type { AnswerPayload } from "./practice/useSkillSession";
import { useDashboard } from "./app/DashboardProvider";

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
  const { reload } = useDashboard();
  const [lesson, setLesson] = useState<CurriculumLessonDetail | null>(null);
  const [index, setIndex] = useState(0);
  const [attempts, setAttempts] = useState<Record<string, Attempt>>({});
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const [summary, setSummary] = useState<{
    correct: number;
    total: number;
    xp: number | null;
    alreadyCompleted: boolean;
  } | null>(null);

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
  const skill = exercise ? skillOf(exercise) : null;
  const itemId = exercise?.id ?? "";

  /** Enunciado no idioma da interface (instrução composta ou `prompt` pronto). */
  const promptOf = useCallback(
    (item: CurriculumExercise) => {
      if (item.type === "image_naming") return t("curriculum.imagePrompt");
      const composed = instructionOf(
        item,
        lesson?.items ?? [],
        lesson?.target_language ?? "",
        locale,
        t,
      );
      return composed ?? item.prompt;
    },
    [lesson, locale, t],
  );

  /** Registra a tentativa: alimenta o progresso por habilidade e as missões. */
  const record = useCallback(
    async (exerciseId: string, result: AnswerPayload) => {
      try {
        const attempt = await apiFetch<AttemptResult>(
          `/curriculum/exercises/${exerciseId}/attempt`,
          {
            method: "POST",
            body: jsonBody({
              answer: result.answer.slice(0, 1000),
              duration_ms: result.durationMs,
              skill: skillOf(
                exercises.find((item) => item.id === exerciseId) ?? exercises[0],
              ),
            }),
          },
        );
        setAttempts((current) => ({
          ...current,
          [exerciseId]: { correct: attempt.correct, score: attempt.score },
        }));
        reload();
        return attempt;
      } catch {
        // Falhou o registro: o aluno continua estudando.
        return null;
      }
    },
    [exercises, reload],
  );

  const submit = useCallback(
    async (payload: AnswerPayload) => {
      if (!itemId) return null;
      return record(itemId, payload);
    },
    [itemId, record],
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
      const graded = Object.values(attempts);
      setSummary({
        correct: graded.filter((item) => item.correct === true).length,
        total: exercises.length,
        xp: result.status === "completed" ? result.xp_earned : null,
        alreadyCompleted: result.status !== "completed",
      });
      reload();
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }

  function next() {
    if (summary) return;
    setNotice(null);
    if (index + 1 < total) {
      setIndex((value) => value + 1);
      return;
    }
    void finish();
  }

  if (error && !lesson) {
    return <p className="text-sm text-red-700">{t("curriculum.error")}</p>;
  }
  if (!lesson) {
    return <p className="text-sm text-body">{t("common.loading")}</p>;
  }

  if (summary) {
    return (
      <ExerciseSummary
        correct={summary.correct}
        total={summary.total}
        xp={summary.xp}
        alreadyCompleted={summary.alreadyCompleted}
        lessonTitle={lesson.title}
      />
    );
  }

  const progress = total ? index / total : 0;
  const checked = exercise ? Boolean(attempts[exercise.id]) : false;

  return (
    <div>
      {exercise ? (
        <PracticeHeader
          eyebrow={skill ? t(SKILL_LABEL[skill]) : "Tangerine Talk"}
          title={lesson.title}
          subtitle={promptOf(exercise)}
          value={progress}
          progressLabel={t("lesson.exerciseOf", {
            current: Math.min(index + 1, total),
            total,
          })}
        />
      ) : null}

      {exercise && skill === "speaking" ? (
        <SpeakingExerciseCard
          key={exercise.id}
          exercise={exercise}
          targetLanguage={lesson.target_language}
          items={lesson.items}
          submit={submit}
          next={next}
        />
      ) : exercise && skill === "listening" ? (
        <ListeningExerciseCard
          key={exercise.id}
          exercise={exercise}
          targetLanguage={lesson.target_language}
          items={lesson.items}
          prompt={promptOf(exercise)}
          submit={submit}
          next={next}
        />
      ) : exercise && skill === "writing" ? (
        <WritingCard
          key={exercise.id}
          exercise={exercise}
          targetLanguage={lesson.target_language}
          task={promptOf(exercise)}
          submit={submit}
          next={next}
        />
      ) : exercise ? (
        <TestingCard
          key={exercise.id}
          exercise={exercise}
          targetLanguage={lesson.target_language}
          task={promptOf(exercise)}
          submit={submit}
          next={next}
        />
      ) : null}

      {exercise?.explanation && checked ? (
        <p className="mt-4 rounded-2xl bg-mist px-4 py-3 text-[14px] text-body">
          {exercise.explanation}
        </p>
      ) : null}

      <div className="mt-6 flex flex-wrap items-center gap-2">
        <button
          type="button"
          onClick={() => void hint()}
          disabled={busy || summary !== null}
          className="rounded-pill border border-line bg-white px-4 py-2 text-xs font-medium text-body transition hover:border-tangerine disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
        >
          💡 {t("lesson.hint")}
        </button>
        <a
          href="/curriculum"
          className="rounded-pill border border-line bg-white px-5 py-2 text-sm font-medium text-body transition hover:border-tangerine focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
        >
          {t("lesson.backToPath")}
        </a>
      </div>

      {notice ? (
        <p role="status" className="mt-4 rounded-xl bg-mist px-4 py-3 text-sm text-body">
          {notice}
        </p>
      ) : null}
    </div>
  );
}
