"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import {
  ApiError,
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

type Status = "loading" | "ready" | "empty" | "completed" | "error";

interface SkillSessionValue {
  session: SkillSession | null;
  exercise: CurriculumExercise | null;
  index: number;
  position: number;
  total: number;
  status: Status;
  result: AttemptResult | null;
  submitting: boolean;
  submit: (payload: AnswerPayload) => Promise<AttemptResult | null>;
  next: () => void;
  retry: () => Promise<void>;
  /** Reabre uma lição concluída para melhorar as estrelas (sem XP). */
  replay: (lessonId: string) => Promise<void>;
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
  const submittingRef = useRef(false);
  // `null` = fila normal; id = revisão daquela lição concluída.
  const replayId = useRef<string | null>(null);

  const load = useCallback(async () => {
    setStatus("loading");
    setResult(null);
    try {
      const query = replayId.current
        ? `&replay=${encodeURIComponent(replayId.current)}`
        : "";
      const data = await apiFetch<SkillSession>(`/me/session?skill=${skill}${query}`);
      setSession(data);
      setIndex(Math.max(0, Math.min(data.position - 1, data.exercises.length - 1)));
      setStatus(
        data.completed ? "completed" : data.exercises.length > 0 ? "ready" : "empty",
      );
    } catch (error) {
      setStatus(error instanceof ApiError && error.status === 404 ? "empty" : "error");
    }
  }, [skill]);

  useEffect(() => {
    void load();
  }, [load]);

  const submit = useCallback(
    async (payload: AnswerPayload) => {
      if (!session || submittingRef.current) return null;
      const exercise = session.exercises[index];
      if (!exercise) return null;
      // O ref bloqueia o segundo clique antes mesmo do React renderizar o
      // estado `submitting`; assim uma resposta nunca vira duas tentativas.
      submittingRef.current = true;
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
        return attempt;
      } finally {
        submittingRef.current = false;
        setSubmitting(false);
      }
    },
    [session, index],
  );

  const next = useCallback(() => {
    if (!session || submittingRef.current) return;
    setResult(null);
    if (index + 1 < session.exercises.length) {
      setIndex((value) => value + 1);
      return;
    }
    // Fim da revisão: volta para a fila normal.
    replayId.current = null;
    void load();
  }, [session, index, load]);

  const replay = useCallback(
    async (lessonId: string) => {
      replayId.current = lessonId;
      await load();
    },
    [load],
  );

  // `index` já começa em `position - 1`; somar os dois contava a retomada
  // duas vezes (a segunda questão pendente aparecia como terceira).
  const position = session ? index + 1 : 1;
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
    replay,
  };
}
