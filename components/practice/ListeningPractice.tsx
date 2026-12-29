"use client";

import { useEffect, useRef, useState } from "react";

import { useI18n } from "@/components/LocaleProvider";
import {
  ArrowIcon,
  CheckIcon,
  ClockIcon,
  CloseIcon,
  PauseIcon,
  PlayIcon,
  RotateIcon,
} from "@/components/icons";
import ExerciseSummary from "@/components/practice/ExerciseSummary";
import PracticeHeader from "@/components/practice/PracticeHeader";
import LessonCompletedNotice from "@/components/practice/LessonCompletedNotice";
import PracticeState from "@/components/practice/PracticeState";
import { useSkillSession, type AnswerPayload } from "@/components/practice/useSkillSession";
import { useTts } from "@/components/practice/useTts";
import type { AttemptResult, CurriculumExercise, CurriculumItem } from "@/lib/api";
import { audioTextOf } from "@/lib/lesson";

import { useDashboard } from "../app/DashboardProvider";

const WAVE = [
  0.4, 0.7, 1, 0.6, 0.85, 0.5, 0.95, 0.65, 0.8, 0.45, 0.9, 0.55, 0.75, 0.35, 0.7, 1, 0.6, 0.8, 0.5,
  0.65,
];

interface ListeningCardProps {
  exercise: CurriculumExercise;
  targetLanguage: string;
  items: CurriculumItem[];
  prompt: string;
  submit: (payload: AnswerPayload) => Promise<AttemptResult | null>;
  next: () => void;
}

/** Cartão de escuta compartilhado pelas telas de prática e pelo player da trilha. */
export function ListeningCard({
  exercise,
  targetLanguage,
  prompt,
  submit,
  next,
}: ListeningCardProps) {
  const { t } = useI18n();
  const { reload } = useDashboard();
  const tts = useTts(targetLanguage);
  const [answer, setAnswer] = useState("");
  const [grade, setGrade] = useState<AttemptResult | null>(null);
  const [slow, setSlow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [typed, setTyped] = useState("");
  const [saveFailed, setSaveFailed] = useState(false);
  const [showTranscript, setShowTranscript] = useState(false);
  const taskRef = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    taskRef.current?.focus();
  }, [exercise.id]);

  useEffect(() => {
    setGrade(null);
    setAnswer("");
    setTyped("");
    setSaveFailed(false);
    setShowTranscript(false);
    tts.stop();
  }, [exercise.id, tts.stop]);

  const options = exercise.options ?? [];
  const hasOptions = options.length > 0;

  async function verify(value: string) {
    if (!value.trim() || busy) return;
    setBusy(true);
    setSaveFailed(false);
    try {
      // O servidor compara a resposta (e, quando precisa, consulta o juiz
      // semântico): o cliente não decide mais se acertou.
      const attempt = await submit({ answer: value, durationMs: 0 });
      if (!attempt) {
        setSaveFailed(true);
        return;
      }
      setGrade(attempt);
      reload();
    } catch {
      setSaveFailed(true);
    } finally {
      setBusy(false);
    }
  }

  const checked = grade !== null ? grade.correct : null;
  const expected = grade?.expected || exercise.answer;
  const transcript = audioTextOf(exercise);
  const seconds = tts.duration;

  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <div className="card flex flex-col items-center p-8">
        <div className="mb-8 flex h-24 w-full items-end justify-center gap-1.5" aria-hidden="true">
          {WAVE.map((height, index) => (
            <span
              key={index}
              className={`w-1.5 origin-center rounded-pill bg-tangerine ${tts.playing ? "anim-wave" : ""}`}
              style={{
                height: `${height * 88}px`,
                animationDelay: `${index * 60}ms`,
                animationDuration: slow ? "1.6s" : "0.9s",
                opacity: tts.playing ? 1 : 0.35,
              }}
            />
          ))}
        </div>
        <button
          type="button"
          onClick={() => {
            if (tts.playing) {
              tts.stop();
              return;
            }
            void tts.play(audioTextOf(exercise), targetLanguage, slow ? 0.7 : 1);
          }}
          aria-label={tts.playing ? t("practice.listening.pause") : t("practice.listening.play")}
          className="flex h-20 w-20 items-center justify-center rounded-full bg-tangerine text-white shadow-cta transition-transform hover:scale-[1.04] active:scale-[0.96] focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-tangerine-tint"
        >
          {tts.playing ? <PauseIcon size={32} /> : <PlayIcon size={32} className="translate-x-0.5" />}
        </button>
        <button
          type="button"
          onClick={() => setSlow((value) => !value)}
          aria-pressed={slow}
          className={`mt-6 inline-flex items-center gap-2 rounded-pill px-5 py-2.5 text-[14px] font-semibold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine ${
            slow
              ? "bg-tangerine text-white"
              : "bg-tangerine-soft text-tangerine-darker hover:bg-tangerine-tint"
          }`}
        >
          <ClockIcon />
          {t("practice.listening.slower")}
        </button>
        <p className="mt-4 text-[13px] text-body-light">
          {seconds > 0
            ? t("practice.listening.meta", {
                duration: `0:${String(seconds).padStart(2, "0")}`,
                label: t("practice.listening.defaultLabel"),
              })
            : t("practice.listening.ready")}
        </p>
      </div>

      <div className="card p-6">
        <h2
          ref={taskRef}
          tabIndex={-1}
          className="mb-5 text-[20px] font-semibold outline-none"
        >
          {prompt}
        </h2>

        {hasOptions ? (
          <div className="space-y-3">
            {options.map((option) => {
              const isCorrect = checked !== null && option === expected;
              const isWrong = checked === false && answer === option;
              return (
                <button
                  key={option}
                  type="button"
                  disabled={checked !== null || busy}
                  onClick={() => {
                    setAnswer(option);
                    void verify(option);
                  }}
                  className={`flex w-full items-center justify-between gap-3 rounded-2xl border px-5 py-4 text-left text-[15px] font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine ${
                    isCorrect
                      ? "border-tangerine bg-tangerine-soft text-tangerine-darker"
                      : isWrong
                        ? "border-ink bg-mist text-ink"
                        : "border-line bg-white text-ink hover:border-tangerine hover:bg-tangerine-soft"
                  }`}
                >
                  {option}
                  {isCorrect ? <CheckIcon size={20} className="shrink-0 text-tangerine" /> : null}
                  {isWrong ? <CloseIcon size={20} className="shrink-0" /> : null}
                </button>
              );
            })}
          </div>
        ) : (
          <div>
            <label htmlFor="listening-answer" className="mb-2 block text-[13px] font-semibold">
              {t("practice.writing.yourAnswer")}
            </label>
            <input
              id="listening-answer"
              value={typed}
              maxLength={1000}
              onChange={(event) => setTyped(event.target.value)}
              disabled={checked !== null}
              className="w-full rounded-2xl border border-line bg-white px-4 py-3 text-[15px] text-ink focus:border-tangerine focus:outline-none focus:ring-[3px] focus:ring-tangerine-tint"
            />
            <button
              type="button"
              disabled={!typed.trim() || checked !== null || busy}
              onClick={() => {
                setAnswer(typed);
                void verify(typed);
              }}
              className="mt-4 w-full rounded-pill bg-tangerine px-5 py-3 text-[15px] font-semibold text-white transition hover:bg-tangerine-dark disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
            >
              {t("practice.writing.check")}
            </button>
          </div>
        )}

        {checked !== null && grade ? (
          <div aria-live="polite" className="mt-5 rounded-2xl bg-tangerine-tint p-4">
            <p className="text-[15px] font-semibold text-tangerine-darker">
              {checked
                ? t("practice.listening.feedbackRight", { xp: 10 })
                : grade.feedback ||
                  t("practice.listening.feedbackWrong", { expected })}
            </p>
            {grade.degraded ? (
              <p className="mt-2 text-[12px] text-body">
                {t("lesson.gradingLocal")}
              </p>
            ) : null}
            <div className="mt-4 flex flex-wrap gap-3">
              {!hasOptions ? (
                <button
                  type="button"
                  aria-expanded={showTranscript}
                  onClick={() => setShowTranscript((value) => !value)}
                  className="inline-flex items-center gap-2 rounded-pill border border-tangerine bg-white px-4 py-2 text-[14px] font-semibold text-tangerine-darker transition-colors hover:bg-tangerine-soft focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
                >
                  {showTranscript
                    ? t("practice.listening.hideTranscript")
                    : t("practice.listening.showTranscript")}
                </button>
              ) : null}
              <button
                type="button"
                onClick={() => {
                  setGrade(null);
                  setAnswer("");
                  setTyped("");
                  setShowTranscript(false);
                }}
                className="inline-flex items-center gap-2 rounded-pill bg-white px-4 py-2 text-[14px] font-semibold text-tangerine-darker"
              >
                <RotateIcon size={15} />
                {t("practice.retry")}
              </button>
              <button
                type="button"
                onClick={next}
                className="inline-flex items-center gap-2 rounded-pill bg-tangerine-dark px-5 py-2 text-[14px] font-semibold text-white shadow-cta"
              >
                {t("practice.continue")}
                <ArrowIcon size={15} />
              </button>
            </div>
            {!hasOptions && showTranscript ? (
              <p className="mt-3 rounded-xl bg-white px-4 py-3 text-[15px] text-ink">
                <span className="font-semibold text-tangerine-darker">
                  {t("lesson.transcript")}
                </span>{" "}
                {transcript}
              </p>
            ) : null}
          </div>
        ) : null}
        {saveFailed ? (
          <p role="alert" className="mt-4 text-[13px] text-body">
            {t("practice.saveFailed")}
          </p>
        ) : null}
      </div>
    </div>
  );
}

export default function ListeningPractice() {
  const { t } = useI18n();
  const { session, exercise, position, total, status, submit, next, retry, replay, lessonDoneXp, summary } =
    useSkillSession("listening");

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
        eyebrow={t("practice.listening.eyebrow", { current: position, total })}
        title={t("practice.listening.title")}
        subtitle={t("practice.listening.subtitle")}
        value={total > 0 ? (position - 1) / total : 0}
        progressLabel={t("practice.exerciseOf", { current: position, total })}
        session={session}
        onReplay={replay}
      />
      <LessonCompletedNotice xp={lessonDoneXp} />

      <ListeningCard
        key={exercise.id}
        exercise={exercise}
        targetLanguage={session.target_language}
        items={session.items}
        prompt={exercise.prompt}
        submit={submit}
        next={next}
      />
    </div>
  );
}
