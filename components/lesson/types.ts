"use client";

import type { CurriculumExercise } from "@/lib/api";

/** O que o componente de habilidade devolve quando o aluno responde. */
export interface ExerciseResult {
  /** Resposta dada (texto, transcrição ou par selecionado). */
  answer: string;
  /** `null` quando o tipo de exercício não tem acerto/erro binário. */
  correct: boolean | null;
  /** Nota de 0 a 100 (pronúncia) ou percentual de acerto. */
  score: number | null;
  /** Tempo que o aluno levou, em milissegundos. */
  durationMs: number;
}

export interface SkillExerciseProps {
  exercise: CurriculumExercise;
  /** Idioma estudado: define a voz do TTS e o idioma do STT. */
  targetLanguage: string;
  onChecked: (result: ExerciseResult) => void;
}
