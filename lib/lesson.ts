/** Helpers do player de lição: ler o `payload` do exercício por habilidade. */

import type { CurriculumExercise, CurriculumItem } from "./api";
import { baseLanguage, languageNameInSentence, type TranslateFn } from "./i18n";

export type ExerciseSkill = "speaking" | "listening" | "writing" | "testing";

export const EXERCISE_SKILLS: ExerciseSkill[] = [
  "speaking",
  "listening",
  "writing",
  "testing",
];

/** Tipos que pertencem a cada habilidade (usado quando o exercício não tem `skill`). */
const SKILL_BY_TYPE: Record<string, ExerciseSkill> = {
  read_aloud: "speaking",
  repeat_after: "speaking",
  answer_spoken: "speaking",
  listen_choose: "listening",
  listen_type: "listening",
  dictation: "listening",
  sentence_tiles: "writing",
  order_words: "writing",
  fill_blank: "writing",
  translate_write: "writing",
  flashcard: "testing",
  multiple_choice: "testing",
  quiz: "testing",
  matching: "testing",
  image_naming: "testing",
  // `translation` é legado do seed: o aluno escreve a tradução (não é teste).
  translation: "writing",
};

/** Tipos cujo enunciado é montado no front, no idioma da interface. */
const INSTRUCTION_TYPES = new Set(["flashcard", "multiple_choice", "translation"]);

export interface MatchingPair {
  left: string;
  right: string;
}

/** A habilidade do exercício (cai no tipo quando o `skill` não veio). */
export function skillOf(exercise: CurriculumExercise): ExerciseSkill {
  const skill = exercise.skill?.toLowerCase();
  if (skill && EXERCISE_SKILLS.includes(skill as ExerciseSkill)) {
    return skill as ExerciseSkill;
  }
  return SKILL_BY_TYPE[exercise.type] ?? "testing";
}

/** O `payload` do exercício (objeto vazio quando não há). */
export function payloadOf(exercise: CurriculumExercise): Record<string, unknown> {
  return exercise.payload ?? {};
}

function stringField(payload: Record<string, unknown>, key: string): string | null {
  const value = payload[key];
  return typeof value === "string" && value.trim() ? value : null;
}

function numberField(payload: Record<string, unknown>, key: string): number | null {
  const value = payload[key];
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

/** A frase que o aluno deve produzir (fala, ditado, texto). */
export function expectedText(exercise: CurriculumExercise): string {
  const payload = payloadOf(exercise);
  return stringField(payload, "expected") ?? exercise.answer;
}

/** Nota mínima para a pronúncia passar (o `min_score` do payload). */
export function minScore(exercise: CurriculumExercise): number {
  const value = numberField(payloadOf(exercise), "min_score");
  if (value === null) return 60;
  return Math.max(0, Math.min(100, Math.round(value)));
}

/** Mínimo de palavras de um texto aberto (padrão 20, como no design). */
export function minWords(exercise: CurriculumExercise): number {
  const value = numberField(payloadOf(exercise), "min_words");
  if (value === null) return 20;
  return Math.max(1, Math.round(value));
}

/** Blocos embaralháveis (`sentence_tiles` e `order_words`). */
export function tilesOf(exercise: CurriculumExercise): string[] {
  const payload = payloadOf(exercise);
  const tiles = payload.tiles;
  if (Array.isArray(tiles)) {
    const words = tiles.filter((tile): tile is string => typeof tile === "string");
    if (words.length >= 2) return words;
  }
  return exercise.answer.split(" ").filter(Boolean);
}

/** Pares do `matching`. */
export function pairsOf(exercise: CurriculumExercise): MatchingPair[] {
  const payload = payloadOf(exercise);
  const pairs = payload.pairs;
  if (!Array.isArray(pairs)) return [];
  const result: MatchingPair[] = [];
  for (const pair of pairs) {
    if (!pair || typeof pair !== "object") continue;
    const left = (pair as { left?: unknown }).left;
    const right = (pair as { right?: unknown }).right;
    if (typeof left === "string" && typeof right === "string" && left && right) {
      result.push({ left, right });
    }
  }
  return result;
}

/** Comparação tolerante que o backend usa (o `answer_normalized` do payload). */
export function normalizedAnswer(exercise: CurriculumExercise): string | null {
  return stringField(payloadOf(exercise), "answer_normalized");
}

/** O áudio a ser tocado no exercício de escuta. */
export function audioTextOf(exercise: CurriculumExercise): string {
  return exercise.audio_text?.trim() || exercise.answer;
}

/** Glosa do item do exercício no idioma da interface (quando houver). */
export function glossFor(
  exercise: CurriculumExercise,
  items: CurriculumItem[],
): string | null {
  if (!exercise.item_id) return null;
  const item = items.find((entry) => entry.id === exercise.item_id);
  const gloss = item?.gloss?.trim();
  return gloss || null;
}

/**
 * Enunciado do exercício no idioma da interface.
 *
 * `flashcard`, `multiple_choice` e `translation` têm a instrução montada aqui
 * (a mesma em qualquer idioma-alvo). Os demais tipos trazem o enunciado
 * pronto — o `null` manda o player usar o `prompt` do exercício.
 */
export function instructionOf(
  exercise: CurriculumExercise,
  items: CurriculumItem[],
  targetLanguage: string,
  locale: string,
  t: TranslateFn,
): string | null {
  const key = stringField(payloadOf(exercise), "instruction_key") ?? exercise.type;
  if (!INSTRUCTION_TYPES.has(key)) return null;

  const monolingual = baseLanguage(locale) === baseLanguage(targetLanguage);
  const language = languageNameInSentence(locale, targetLanguage);
  const term = glossFor(exercise, items) ?? exercise.prompt;

  if (key === "flashcard" || (key === "multiple_choice" && monolingual)) {
    return t("lesson.whatIsTranslation", { term: exercise.prompt });
  }
  if (key === "multiple_choice") {
    return t("lesson.howDoYouSay", { term, language });
  }
  return t("lesson.translateTo", { term, language });
}

/** Embaralha sem repetir (Fisher–Yates). */
export function shuffle<T>(items: T[]): T[] {
  const result = [...items];
  for (let index = result.length - 1; index > 0; index -= 1) {
    const target = Math.floor(Math.random() * (index + 1));
    [result[index], result[target]] = [result[target], result[index]];
  }
  return result;
}
