"use client";

import { useEffect, useRef, useState } from "react";

import { apiFetch, jsonBody, type AttemptResult, type PronunciationScore } from "@/lib/api";
import { audioTextOf, expectedText, minScore } from "@/lib/lesson";
import { useI18n } from "../LocaleProvider";
import AudioPlayButton from "./AudioPlayButton";
import { FeedbackBox, ScoreBadge, TextField } from "./parts";
import type { SkillExerciseProps } from "./types";
import { useRecorder } from "./useRecorder";

const WORD_STYLES: Record<string, string> = {
  ok: "bg-emerald-50 text-emerald-700 border-emerald-200",
  close: "bg-amber-50 text-amber-700 border-amber-200",
  wrong: "bg-red-50 text-red-700 border-red-200",
  missing: "bg-mist text-body border-line line-through",
  extra: "bg-mist text-body border-line italic",
};

/**
 * Exercício de fala: o aluno ouve a frase, grava e recebe a nota palavra a
 * palavra (o que o STT ouviu × o que era para dizer).
 */
export default function SpeakingExercise({
  exercise,
  targetLanguage,
  onChecked,
}: SkillExerciseProps) {
  const { t } = useI18n();
  const recorder = useRecorder(targetLanguage);
  const [score, setScore] = useState<PronunciationScore | null>(null);
  const [attempt, setAttempt] = useState<AttemptResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const [typed, setTyped] = useState("");
  const [typingMode, setTypingMode] = useState(false);
  const startedAt = useRef(0);

  const expected = expectedText(exercise);
  const threshold = minScore(exercise);

  useEffect(() => {
    if (!recorder.transcript || score) return;
    void grade(recorder.transcript);
    // Só reage à transcrição nova.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [recorder.transcript]);

  async function grade(transcript: string) {
    setBusy(true);
    setFailed(false);
    try {
      const result = await apiFetch<PronunciationScore>("/tutor/score/pronunciation", {
        method: "POST",
        body: jsonBody({
          expected,
          transcript,
          language: targetLanguage,
          min_score: threshold,
        }),
      });
      setScore(result);
      const recorded = await onChecked({
        answer: transcript,
        durationMs: startedAt.current ? Date.now() - startedAt.current : 0,
      });
      if (recorded) setAttempt(recorded);
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  }

  async function handleStart() {
    setScore(null);
    setAttempt(null);
    setFailed(false);
    recorder.reset();
    startedAt.current = Date.now();
    await recorder.start();
  }

  function toggleTyping() {
    setTypingMode((current) => !current);
    setScore(null);
    setAttempt(null);
    setFailed(false);
    recorder.reset();
  }

  const recording = recorder.state === "recording";
  const processing = recorder.state === "processing" || busy;

  return (
    <div className="mt-4">
      <AudioPlayButton
        text={audioTextOf(exercise)}
        language={targetLanguage}
        label={t("lesson.listenModel")}
        variant="primary"
      />

      {typingMode ? (
        <>
          <TextField
            value={typed}
            onChange={(value) => {
              setTyped(value);
              setScore(null);
            }}
            placeholder={t("lesson.typeYourAnswer")}
          />
          <button
            type="button"
            onClick={() => void grade(typed)}
            disabled={busy || !typed.trim()}
            className="mt-3 rounded-pill bg-tangerine px-5 py-2 text-sm font-semibold text-white transition hover:bg-tangerine-dark disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
          >
            {busy ? t("lesson.checking") : t("lesson.check")}
          </button>
        </>
      ) : (
        <>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => void handleStart()}
              disabled={recording || processing}
              className="rounded-pill bg-ink px-5 py-2 text-sm font-semibold text-white transition hover:bg-black disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
            >
              {recording ? t("lesson.speaking") : t("lesson.record")}
            </button>
            {recording ? (
              <button
                type="button"
                onClick={() => void recorder.stop()}
                className="rounded-pill border border-line px-4 py-2 text-xs font-medium text-body transition hover:border-tangerine focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
              >
                {t("lesson.stopRecording")}
              </button>
            ) : null}
            {score ? <ScoreBadge score={score.score} /> : null}
          </div>

          <button
            type="button"
            onClick={toggleTyping}
            className="mt-3 rounded-pill border border-line px-4 py-2 text-xs font-medium text-body transition hover:border-tangerine focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
          >
            {t("lesson.typeInstead")}
          </button>
        </>
      )}

      {recorder.error ? (
        <FeedbackBox tone="error">{recorder.error}</FeedbackBox>
      ) : null}
      {failed ? (
        <FeedbackBox tone="error">{t("lesson.speakAgain")}</FeedbackBox>
      ) : null}

      {score ? (
        <>
          <p className="mt-4 text-xs font-semibold uppercase tracking-wide text-tangerine-dark">
            {t("lesson.heard")}
          </p>
          <ul className="mt-2 flex flex-wrap gap-1.5">
            {score.words.map((word, index) => (
              <li
                key={`${word.expected ?? word.heard}-${index}`}
                className={`rounded-xl border px-2.5 py-1 text-sm ${
                  WORD_STYLES[word.status] ?? WORD_STYLES.missing
                }`}
              >
                {word.expected ?? word.heard}
                {word.syllables && word.syllables.length > 1 ? (
                  <span className="ml-1 text-[11px] text-body">
                    {word.syllables.join("-")}
                  </span>
                ) : null}
              </li>
            ))}
          </ul>
          <FeedbackBox tone={attempt?.correct ?? score.passed ? "ok" : "error"}>
            {attempt?.feedback
              ? attempt.feedback
              : score.passed
                ? t("lesson.pronunciationGood", { score: score.score })
                : t("lesson.pronunciationLow", { score: score.score, threshold })}
          </FeedbackBox>
          {attempt?.degraded ? (
            <p className="mt-2 text-xs text-body">{t("lesson.gradingLocal")}</p>
          ) : null}
        </>
      ) : null}
    </div>
  );
}
