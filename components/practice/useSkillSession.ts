"use client";

import { useCallback, useEffect, useState } from "react";

import {
  apiFetch,
  jsonBody,
  type AttemptResult,
  type CurriculumExercise,
  type SkillSession,
} from "@/lib/api";

export interface AnswerPayload {
  answer: string;
  correct: boolean | null;
  score: number | null;
  durationMs: number;
}

type Status = "loading" | "ready" | "empty" | "error";

interface SkillSessionValue {
  session: SkillSession | null;
  exercise: CurriculumExercise | null;
  index: number;
  position: number;
  total: number;
  status: Status;
  result: AttemptResult | null;
  submitting: boolean;
  submit: (payload: AnswerPayload) => Promise<void>;
  next: () => void;
  retry: () => Promise<void>;
}

/**
 * Fila de exercícios de uma habilidade.
 *
 * A API devolve a lição corrente filtrada pela habilidade; o hook controla
 * qual exercício está na tela, registra a tentativa (XP e missões) e, ao
 * chegar no fim, recarrega a sessão — o backend então entrega a próxima lição.
 */
export function useSkillSession(skill: string): SkillSessionValue {
  const [session, setSession] = useState<SkillSession | null>(null);
  const [index, setIndex] = useState(0);
  const [status, setStatus] = useState<Status>("loading");
  const [result, setResult] = useState<AttemptResult | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const load = useCallback(async () => {
    setStatus("loading");
    setResult(null);
    try {
      const data = await apiFetch<SkillSession>(`/me/session?skill=${skill}`);
      setSession(data);
      setIndex(Math.max(0, Math.min(data.position - 1, data.exercises.length - 1)));
      setStatus(data.exercises.length > 0 ? "ready" : "empty");
    } catch {
      setStatus("error");
    }
  }, [skill]);

  useEffect(() => {
    void load();
  }, [load]);

  const submit = useCallback(
    async (payload: AnswerPayload) => {
      if (!session) return;
      const exercise = session.exercises[index];
      if (!exercise) return;
      setSubmitting(true);
      try {
        const attempt = await apiFetch<AttemptResult>(
          `/curriculum/exercises/${exercise.id}/attempt`,
          {
            method: "POST",
            body: jsonBody({
              answer: payload.answer,
              correct: payload.correct,
              score: payload.score,
              duration_ms: payload.durationMs,
            }),
          },
        );
        setResult(attempt);
      } catch {
        // Sem registro a tela ainda pode seguir; o resultado fica visível.
        setResult(null);
      } finally {
        setSubmitting(false);
      }
    },
    [session, index],
  );

  const next = useCallback(() => {
    if (!session) return;
    setResult(null);
    if (index + 1 < session.exercises.length) {
      setIndex((value) => value + 1);
      return;
    }
    void load();
  }, [session, index, load]);

  const position = session ? Math.min(session.position + index, session.total || 1) : 1;
  const exercise = session?.exercises[index] ?? null;

  return {
    session,
    exercise,
    index,
    position,
    total: session?.total ?? 0,
    status,
    result,
    submitting,
    submit,
    next,
    retry: load,
  };
}
