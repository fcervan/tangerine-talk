"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { useI18n } from "@/components/LocaleProvider";
import { ArrowIcon, MicIcon, RotateIcon, SpeakerIcon } from "@/components/icons";
import { useRecorder } from "@/components/lesson/useRecorder";
import ExerciseSummary from "@/components/practice/ExerciseSummary";
import PracticeHeader from "@/components/practice/PracticeHeader";
import LessonCompletedNotice from "@/components/practice/LessonCompletedNotice";
import PracticeState from "@/components/practice/PracticeState";
import { useSkillSession, type AnswerPayload } from "@/components/practice/useSkillSession";
import { useTts } from "@/components/practice/useTts";
import {
  apiFetch,
  jsonBody,
  type AttemptResult,
  type CurriculumExercise,
  type CurriculumItem,
  type PronunciationScore,
} from "@/lib/api";
import { expectedText, glossFor, minScore } from "@/lib/lesson";

import { useDashboard } from "../app/DashboardProvider";

const WORD_CLASS: Record<string, string> = {
  ok: "text-ink",
  close: "text-tangerine-darker",
  wrong: "text-tangerine-darker underline decoration-tangerine decoration-2 underline-offset-4",
  missing:
    "text-tangerine-darker line-through decoration-tangerine decoration-2 underline-offset-4",
  extra: "text-body-light italic",
};

interface SpeakingCardProps {
  exercise: CurriculumExercise;
  targetLanguage: string;
  items: CurriculumItem[];
  submit: (payload: AnswerPayload) => Promise<AttemptResult | null>;
  next: () => void;
}

/**
 * Cartão de fala compartilhado pelas telas de prática e pelo player da trilha.
 */
export function SpeakingCard({
  exercise,
  targetLanguage,
  items,
  submit,
  next,
}: SpeakingCardProps) {
  const { t } = useI18n();
  const { reload } = useDashboard();
  // Preferência de gravação: clique manual (padrão) ou mãos livres com VAD.
  const [handsFree, setHandsFree] = useState(false);
  useEffect(() => {
    setHandsFree(window.localStorage.getItem("tt_speech_mode") === "hands-free");
  }, []);
  const recorder = useRecorder(targetLanguage, {
    mode: handsFree ? "hands-free" : "push",
  });
  const tts = useTts(targetLanguage);
  const [score, setScore] = useState<PronunciationScore | null>(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const [typedOpen, setTypedOpen] = useState(false);
  const [typedText, setTypedText] = useState("");
  const startedAt = useRef(0);
  const taskRef = useRef<HTMLParagraphElement>(null);

  useEffect(() => {
    taskRef.current?.focus();
  }, [exercise.id]);

  const sentence = expectedText(exercise);
  const gloss = glossFor(exercise, items);

  const resetRecorder = recorder.reset;
  const reset = useCallback(() => {
    setScore(null);
    setFailed(false);
    setTypedOpen(false);
    setTypedText("");
    resetRecorder();
  }, [resetRecorder]);

  useEffect(() => {
    reset();
    tts.stop();
  }, [exercise.id, reset, tts.stop]);

  const grade = useCallback(
    async (transcript: string) => {
      setBusy(true);
      setFailed(false);
      try {
        const result = await apiFetch<PronunciationScore>(
          "/tutor/score/pronunciation",
          {
            method: "POST",
            body: jsonBody({
              expected: expectedText(exercise),
              transcript,
              language: targetLanguage,
              min_score: minScore(exercise),
            }),
          },
        );
        await submit({
          answer: transcript,
          durationMs: startedAt.current ? Date.now() - startedAt.current : 0,
        });
        setScore(result);
        reload();
      } catch {
        setFailed(true);
      } finally {
        setBusy(false);
      }
    },
    [exercise, submit, reload, targetLanguage],
  );

  useEffect(() => {
    if (recorder.transcript && !score && !busy) void grade(recorder.transcript);
    // Reage só à transcrição nova.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [recorder.transcript]);

  async function toggleRecording() {
    if (recorder.state === "recording") {
      await recorder.stop();
      return;
    }
    reset();
    startedAt.current = Date.now();
    await recorder.start();
  }

  const recording = recorder.state === "recording";
  const processing = recorder.state === "processing" || busy;
  const wrongWords = score?.words.filter((word) => !["ok", "close"].includes(word.status)) ?? [];

  return (
    <div className="card mx-auto max-w-2xl p-6 text-center sm:p-10">
      <button
        type="button"
        aria-label={t(
          tts.playing ? "practice.speaking.stopListenAria" : "practice.speaking.listenAria",
        )}
        onClick={() => {
          if (tts.playing) tts.stop();
          else void tts.play(sentence, targetLanguage);
        }}
        className="mx-auto mb-5 flex h-11 w-11 items-center justify-center rounded-full bg-tangerine-soft text-tangerine transition hover:bg-tangerine-tint focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
      >
        {tts.playing ? (
          <span className="h-3 w-3 rounded-[2px] bg-tangerine" />
        ) : (
          <SpeakerIcon size={18} />
        )}
      </button>

      <p
        ref={taskRef}
        tabIndex={-1}
        className="text-[24px] font-semibold leading-snug outline-none sm:text-[28px]"
      >
        {score
          ? score.words.map((word, index) => (
              <span key={`${word.expected ?? word.heard}-${index}`} className={WORD_CLASS[word.status]}>
                {word.expected ?? word.heard}{" "}
              </span>
            ))
          : sentence}
      </p>
      {gloss && !score ? (
        <p className="mt-3 text-[15px] text-body">{gloss}</p>
      ) : null}

      <div className="mt-10 flex flex-col items-center">
        {score ? (
          <div className="w-full">
            <p className="text-[56px] font-bold leading-none text-tangerine-darker">
              {score.score}%
            </p>
            <p className="mt-2 text-[15px] text-body">
              {score.passed ? t("practice.speaking.feedback") : t("practice.speaking.feedbackLow")}
            </p>
            <button
              type="button"
              onClick={() =>
                void tts.play(
                  score.passed
                    ? t("practice.speaking.feedback")
                    : t("practice.speaking.feedbackLow"),
                  targetLanguage,
                )
              }
              className="mt-3 inline-flex items-center gap-2 rounded-pill border border-line px-3 py-1.5 text-[12px] font-medium text-body transition hover:border-tangerine focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
            >
              <SpeakerIcon size={14} />
              {t("practice.speaking.hearFeedback")}
            </button>
            {score.ipa_expected || score.ipa_transcript ? (
              <div className="mt-3 space-y-1 text-[13px] text-body">
                {score.ipa_expected ? (
                  <p>
                    <span className="font-semibold text-ink">
                      {t("practice.speaking.ipaExpected")}:
                    </span>{" "}
                    <span className="font-mono">/{score.ipa_expected}/</span>
                  </p>
                ) : null}
                {score.ipa_transcript ? (
                  <p>
                    <span className="font-semibold text-ink">
                      {t("practice.speaking.ipaHeard")}:
                    </span>{" "}
                    <span className="font-mono">/{score.ipa_transcript}/</span>
                  </p>
                ) : null}
              </div>
            ) : null}

            {wrongWords.length > 0 ? (
              <div className="mt-5">
                <p className="mb-2 text-[12px] font-semibold uppercase tracking-[0.12em] text-body-light">
                  {t("practice.speaking.wordsWrong")}
                </p>
                <div className="flex flex-wrap justify-center gap-2">
                  {wrongWords.map((word, index) => (
                    <span
                      key={`${word.expected ?? word.heard}-${index}`}
                      className="rounded-pill bg-tangerine-soft px-4 py-2 text-[14px] font-medium text-tangerine-darker"
                    >
                      {word.expected ?? word.heard}
                      {word.syllables && word.syllables.length > 1 ? (
                        <span className="ml-2 text-[12px] font-normal text-body">
                          {word.syllables.join("-")}
                        </span>
                      ) : null}
                    </span>
                  ))}
                </div>
              </div>
            ) : null}

            <div className="mt-8 flex flex-wrap justify-center gap-3">
              <button
                type="button"
                onClick={reset}
                className="inline-flex items-center gap-2 rounded-pill bg-tangerine-soft px-5 py-3 text-[15px] font-semibold text-tangerine-darker transition hover:bg-tangerine-tint focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
              >
                <RotateIcon size={16} />
                {t("practice.retry")}
              </button>
              <button
                type="button"
                onClick={next}
                className="inline-flex items-center gap-3 rounded-pill bg-tangerine-dark py-2 pl-6 pr-2 text-[15px] font-semibold text-white shadow-cta transition-transform hover:scale-[1.04] active:scale-[0.96] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
              >
                {t("practice.continue")}
                <span className="flex h-8 w-8 items-center justify-center rounded-full bg-white text-tangerine">
                  <ArrowIcon size={16} />
                </span>
              </button>
            </div>
          </div>
        ) : (
          <>
            <div className="relative">
              {recording ? (
                <>
                  <span className="anim-ring absolute inset-0 rounded-full bg-tangerine/30" />
                  <span
                    className="anim-ring absolute inset-0 rounded-full bg-tangerine/20"
                    style={{ animationDelay: "0.3s" }}
                  />
                </>
              ) : null}
              <button
                type="button"
                onClick={() => void toggleRecording()}
                disabled={processing}
                aria-label={
                  recording ? t("practice.speaking.stopAria") : t("practice.speaking.recordAria")
                }
                className={`relative flex h-24 w-24 items-center justify-center rounded-full text-white shadow-cta transition-transform focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-tangerine-tint disabled:opacity-70 ${
                  recording ? "scale-110 bg-tangerine-dark" : "bg-tangerine hover:scale-[1.04] active:scale-[0.96]"
                }`}
              >
                <MicIcon size={36} />
              </button>
            </div>
            <p className="mt-5 text-[15px] font-semibold text-tangerine-darker">
              {recording
                ? t("practice.speaking.recording")
                : processing
                  ? t("practice.loading")
                  : t("practice.speaking.record")}
            </p>
            <button
              type="button"
              onClick={() => {
                const nextMode = !handsFree;
                setHandsFree(nextMode);
                window.localStorage.setItem(
                  "tt_speech_mode",
                  nextMode ? "hands-free" : "push",
                );
              }}
              aria-pressed={handsFree}
              className="mt-3 inline-flex items-center gap-2 rounded-pill border border-line px-3 py-1.5 text-[12px] font-medium text-body transition hover:border-tangerine focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
            >
              {handsFree
                ? t("practice.speaking.modeHandsFree")
                : t("practice.speaking.modePush")}
            </button>
            <button
              type="button"
              onClick={() => setTypedOpen((value) => !value)}
              className="mt-4 text-[13px] font-semibold text-body underline decoration-line underline-offset-4 hover:text-tangerine-darker focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
            >
              {t("practice.speaking.typeInstead")}
            </button>
            {typedOpen ? (
              <form
                className="mt-3 w-full"
                onSubmit={(event) => {
                  event.preventDefault();
                  if (typedText.trim() && !processing) void grade(typedText.trim());
                }}
              >
                <label htmlFor="speaking-transcript" className="sr-only">
                  {t("practice.speaking.typeInstead")}
                </label>
                <div className="flex flex-col gap-2 sm:flex-row">
                  <input
                    id="speaking-transcript"
                    value={typedText}
                    maxLength={1000}
                    onChange={(event) => setTypedText(event.target.value)}
                    placeholder={t("practice.speaking.typedPlaceholder")}
                    className="min-w-0 flex-1 rounded-pill border border-line bg-white px-4 py-2.5 text-[14px] text-ink outline-none focus:border-tangerine focus:ring-2 focus:ring-tangerine-tint"
                  />
                  <button
                    type="submit"
                    disabled={!typedText.trim() || processing}
                    className="rounded-pill bg-tangerine-dark px-5 py-2.5 text-[14px] font-semibold text-white disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
                  >
                    {t("practice.writing.check")}
                  </button>
                </div>
              </form>
            ) : null}
            {failed || recorder.error ? (
              <p role="status" className="mt-3 text-[13px] text-body">
                {failed
                  ? t("practice.saveFailed")
                  : (recorder.error ?? t("practice.speaking.noSpeech"))}
              </p>
            ) : null}
          </>
        )}
      </div>
    </div>
  );
}

export default function SpeakingPractice() {
  const { t } = useI18n();
  const { session, exercise, position, total, status, submit, next, retry, replay, lessonDoneXp, summary } =
    useSkillSession("speaking");

  if (summary) {
    return (
      <ExerciseSummary
        correct={summary.correct}
        total={summary.total}
        xp={lessonDoneXp}
        lessonTitle={session?.lesson.title}
        unitTitle={session?.unit.title}
        reviewLessons={session?.review_lessons ?? []}
        onReplay={replay}
      />
    );
  }

  if (status !== "ready" || !exercise || !session) {
    return <PracticeState
      status={status === "ready" ? "loading" : status}
      onRetry={retry}
      session={session}
      onReplay={replay}
    />;
  }

  return (
    <div>
      <PracticeHeader
        eyebrow={t("practice.speaking.eyebrow", { current: position, total })}
        title={t("practice.speaking.title")}
        subtitle={t("practice.speaking.subtitle")}
        value={total > 0 ? (position - 1) / total : 0}
        progressLabel={t("practice.exerciseOf", { current: position, total })}
        session={session}
        onReplay={replay}
      />
      <LessonCompletedNotice xp={lessonDoneXp} />

      <SpeakingCard
        key={exercise.id}
        exercise={exercise}
        targetLanguage={session.target_language}
        items={session.items}
        submit={submit}
        next={next}
      />
    </div>
  );
}
