"use client";

import type { AttemptResult, CurriculumExercise } from "@/lib/api";

/** O que o componente de habilidade devolve quando o aluno responde. */
export interface ExerciseResult {
  /** Resposta dada (texto, transcrição ou pares selecionados). */
  answer: string;
  /** Tempo que o aluno levou, em milissegundos. */
  durationMs: number;
}

export interface SkillExerciseProps {
  exercise: CurriculumExercise;
  /** Idioma estudado: define a voz do TTS e o idioma do STT. */
  targetLanguage: string;
  /**
   * Registra a tentativa no servidor. A correção volta no `AttemptResult`;
   * o componente usa o veredito do servidor para exibir o feedback.
   */
  onChecked: (result: ExerciseResult) => Promise<AttemptResult | null>;
}
