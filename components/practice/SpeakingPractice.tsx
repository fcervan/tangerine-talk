"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { useI18n } from "@/components/LocaleProvider";
import { ArrowIcon, MicIcon, RotateIcon, SpeakerIcon } from "@/components/icons";
import { useRecorder } from "@/components/lesson/useRecorder";
import PracticeHeader from "@/components/practice/PracticeHeader";
import PracticeState from "@/components/practice/PracticeState";
import { useSkillSession } from "@/components/practice/useSkillSession";
import { useTts } from "@/components/practice/useTts";
import {
  apiFetch,
  jsonBody,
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

export default function SpeakingPractice() {
  const { t } = useI18n();
  const { reload } = useDashboard();
  const { session, exercise, position, total, status, submit, next, retry } =
    useSkillSession("speaking");
  const recorder = useRecorder(session?.target_language ?? "en-US");
  const tts = useTts(session?.target_language ?? "en-US");
  const [score, setScore] = useState<PronunciationScore | null>(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const startedAt = useRef(0);

  const sentence = exercise ? expectedText(exercise) : "";
  const gloss = exercise ? glossFor(exercise, session?.items ?? []) : null;

  const reset = useCallback(() => {
    setScore(null);
    setFailed(false);
    recorder.reset();
  }, [recorder]);

  useEffect(() => {
    reset();
    // Cada exercício novo começa limpo.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [exercise?.id]);

  const grade = useCallback(
    async (transcript: string) => {
      if (!exercise) return;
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
              min_score: minScore(exercise),
            }),
          },
        );
        setScore(result);
        await submit({
          answer: transcript,
          correct: result.passed,
          score: result.score,
          durationMs: startedAt.current ? Date.now() - startedAt.current : 0,
        });
        reload();
      } catch {
        setFailed(true);
      } finally {
        setBusy(false);
      }
    },
    [exercise, submit, reload],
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

  if (status !== "ready" || !exercise || !session) {
    return <PracticeState status={status === "ready" ? "loading" : status} onRetry={retry} />;
  }

  const recording = recorder.state === "recording";
  const processing = recorder.state === "processing" || busy;
  const wrongWords = score?.words.filter((word) => !["ok", "close"].includes(word.status)) ?? [];

  return (
    <div>
      <PracticeHeader
        eyebrow={t("practice.speaking.eyebrow", { current: position, total })}
        title={t("practice.speaking.title")}
        subtitle={t("practice.speaking.subtitle")}
        value={total > 0 ? (position - 1) / total : 0}
        progressLabel={t("practice.exerciseOf", { current: position, total })}
      />

      <div className="card mx-auto max-w-2xl p-6 text-center sm:p-10">
        <button
          type="button"
          aria-label={t("practice.speaking.listenAria")}
          onClick={() => void tts.play(sentence, session.target_language)}
          className="mx-auto mb-5 flex h-11 w-11 items-center justify-center rounded-full bg-tangerine-soft text-tangerine transition hover:bg-tangerine-tint focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
        >
          {tts.playing ? (
            <span className="h-3 w-3 rounded-[2px] bg-tangerine" />
          ) : (
            <SpeakerIcon size={18} />
          )}
        </button>

        <p className="text-[24px] font-semibold leading-snug sm:text-[28px]">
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
              {failed || recorder.error ? (
                <p role="status" className="mt-3 text-[13px] text-body">
                  {recorder.error ?? t("practice.speaking.noSpeech")}
                </p>
              ) : null}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
