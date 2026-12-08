"use client";

import { useEffect, useRef, useState } from "react";

import { useI18n } from "@/components/LocaleProvider";
import { ArrowIcon, CheckIcon, RotateIcon } from "@/components/icons";
import Mascot from "@/components/Mascot";
import PracticeHeader from "@/components/practice/PracticeHeader";
import PracticeState from "@/components/practice/PracticeState";
import { useSkillSession } from "@/components/practice/useSkillSession";
import {
  apiFetch,
  jsonBody,
  type TextScore,
  type TutorCorrectionResult,
} from "@/lib/api";
import { expectedText, instructionOf, minWords, shuffle, tilesOf } from "@/lib/lesson";
import { languageNameInSentence } from "@/lib/i18n";

import { useDashboard } from "../app/DashboardProvider";

export default function WritingPractice() {
  const { t, locale } = useI18n();
  const { reload } = useDashboard();
  const { session, exercise, position, total, status, submit, next, retry, replay } =
    useSkillSession("writing");
  const [text, setText] = useState("");
  const [correction, setCorrection] = useState<TutorCorrectionResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const taskRef = useRef<HTMLParagraphElement>(null);

  useEffect(() => {
    taskRef.current?.focus();
  }, [exercise?.id]);
  const [pool, setPool] = useState<string[]>([]);
  const [picked, setPicked] = useState<number[]>([]);
  const [tileResult, setTileResult] = useState<boolean | null>(null);

  useEffect(() => {
    setText("");
    setCorrection(null);
    setFailed(false);
    setPicked([]);
    setTileResult(null);
    const tiles =
      exercise && (exercise.type === "sentence_tiles" || exercise.type === "order_words")
        ? tilesOf(exercise)
        : [];
    setPool(tiles.length >= 2 ? shuffle(tiles) : []);
  }, [exercise]);

  if (status !== "ready" || !exercise || !session) {
    return <PracticeState
      status={status === "ready" ? "loading" : status}
      onRetry={retry}
      session={session}
      onReplay={replay}
    />;
  }

  const words = text.trim() ? text.trim().split(/\s+/).length : 0;
  const openWriting = exercise.type === "free_write";
  const expectedWords = expectedText(exercise).trim().split(/\s+/).filter(Boolean).length;
  const target = openWriting ? minWords(exercise) : Math.max(1, expectedWords);
  const task =
    instructionOf(exercise, session.items, session.target_language, locale, t) ??
    exercise.prompt;
  const isTiles = pool.length >= 2;

  async function verifyTiles() {
    if (!exercise || isTiles === false || picked.length === 0 || busy) return;
    setBusy(true);
    setFailed(false);
    const answer = picked.map((index) => pool[index]).join(" ");
    const normalize = (value: string) =>
      value
        .toLowerCase()
        .normalize("NFD")
        .replace(/\p{Diacritic}/gu, "")
        .replace(/[^\p{L}\p{N}\s]/gu, "")
        .replace(/\s+/g, " ")
        .trim();
    const ok = normalize(answer) === normalize(exercise.answer);
    try {
      await submit({ answer, correct: ok, score: ok ? 100 : 40, durationMs: 0 });
      setPicked([]);
      setTileResult(ok);
      reload();
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  }

  async function verify() {
    if (!exercise || !text.trim() || busy) return;
    setBusy(true);
    setFailed(false);
    try {
      // Tradução e lacuna têm gabarito fechado: a comparação determinística
      // decide o acerto (inclusive offline). O tutor entra para explicar o
      // erro, não para mudar a nota por variação de modelo.
      const scored = openWriting
        ? null
        : await apiFetch<TextScore>("/tutor/score/text", {
            method: "POST",
            body: jsonBody({ expected: exercise.answer, answer: text }),
          });
      let result: TutorCorrectionResult;
      if (scored?.correct) {
        result = {
          ok: true,
          correct: true,
          feedback: "",
          score: 100,
          summary: t("practice.writing.correctSummary"),
          items: [],
          corrected_text: text,
          provider: null,
          model: null,
          status: "ok",
          message: "",
          tried: [],
        };
      } else {
        result = await apiFetch<TutorCorrectionResult>("/tutor/correct", {
          method: "POST",
          body: jsonBody({
            expected: exercise.answer,
            answer: text,
            task,
            min_words: target,
            ui_language: locale,
            target_language: session?.target_language,
          }),
        });
      }
      const correct = openWriting ? result.score >= 60 : Boolean(scored?.correct);
      await submit({
        answer: text,
        correct,
        score: correct ? 100 : result.score,
        durationMs: 0,
      });
      setCorrection({ ...result, correct });
      reload();
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  }

  const items = correction?.items ?? [];

  return (
    <div>
      <PracticeHeader
        eyebrow={t("practice.writing.eyebrow", { current: position, total })}
        title={t("practice.writing.title")}
        subtitle={t("practice.writing.subtitle")}
        value={total > 0 ? (position - 1) / total : 0}
        progressLabel={t("practice.exerciseOf", { current: position, total })}
        session={session}
        onReplay={replay}
      />

      <div className="grid gap-6 lg:grid-cols-[1.1fr_0.9fr]">
        <div className="card p-6">
          <div className="mb-6 flex items-start gap-3">
            <Mascot size={44} className="shrink-0" />
            <p
              ref={taskRef}
              tabIndex={-1}
              className="bubble rounded-[20px] px-5 py-4 text-[16px] font-medium text-ink outline-none"
            >
              {task}
            </p>
          </div>

          {isTiles ? (
            <div>
              <p className="mb-2 block text-[13px] font-semibold">
                {t("practice.writing.yourAnswer")}
              </p>
              <div className="min-h-[64px] rounded-2xl border border-line bg-white p-3">
                {picked.length === 0 ? (
                  <p className="px-1 py-2 text-[14px] text-body-light">
                    {t("practice.writing.tilesHint")}
                  </p>
                ) : (
                  <div className="flex flex-wrap gap-2">
                    {picked.map((index) => (
                      <button
                        key={`picked-${index}`}
                        type="button"
                        disabled={tileResult !== null}
                        onClick={() =>
                          setPicked((current) => current.filter((entry) => entry !== index))
                        }
                        className="rounded-xl border border-tangerine bg-tangerine-soft px-3 py-2 text-[15px] font-medium text-tangerine-darker"
                      >
                        {pool[index]}
                      </button>
                    ))}
                  </div>
                )}
              </div>
              <div className="mt-3 flex flex-wrap gap-2">
                {pool.map((tile, index) =>
                  picked.includes(index) ? null : (
                    <button
                      key={`tile-${index}`}
                      type="button"
                      disabled={tileResult !== null}
                      onClick={() => setPicked((current) => [...current, index])}
                      className="rounded-xl border border-line bg-white px-3 py-2 text-[15px] font-medium text-ink shadow-card transition-transform hover:scale-[1.03] active:scale-[0.97] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
                    >
                      {tile}
                    </button>
                  ),
                )}
              </div>
            </div>
          ) : (
            <>
              <label htmlFor="writing-answer" className="mb-2 block text-[13px] font-semibold">
                {t("practice.writing.yourAnswer")}
              </label>
              <textarea
                id="writing-answer"
                value={text}
                onChange={(event) => {
                  setText(event.target.value);
                  setCorrection(null);
                }}
                rows={7}
                maxLength={1000}
                placeholder={t("practice.writing.placeholder", {
                  language: languageNameInSentence(locale, session.target_language),
                })}
                className="w-full resize-none rounded-2xl border border-line bg-white p-4 text-[16px] leading-relaxed text-ink outline-none focus:border-tangerine focus:ring-[3px] focus:ring-tangerine-tint"
              />
            </>
          )}

          <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
            <span
              className={`text-[13px] ${
                !isTiles && words >= target
                  ? "font-semibold text-tangerine-darker"
                  : "text-body-light"
              }`}
            >
              {isTiles
                ? t("practice.writing.tilesCount", { count: picked.length })
                : t("practice.writing.words", { count: words, target })}
            </span>
            <button
              type="button"
              onClick={() => void (isTiles ? verifyTiles() : verify())}
              disabled={
                isTiles
                  ? picked.length === 0 || busy || tileResult !== null
                  : words === 0 || busy || correction !== null
              }
              className="inline-flex items-center gap-3 rounded-pill bg-tangerine-dark py-2 pl-6 pr-2 text-[15px] font-semibold text-white shadow-cta transition-transform hover:scale-[1.04] active:scale-[0.96] disabled:pointer-events-none disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
            >
              {busy ? t("practice.writing.checking") : t("practice.writing.check")}
              <span className="flex h-8 w-8 items-center justify-center rounded-full bg-white text-tangerine">
                <ArrowIcon size={16} />
              </span>
            </button>
          </div>
        </div>

        <div className="card p-6">
          {tileResult !== null ? (
            <div className="flex h-full min-h-[240px] flex-col items-center justify-center text-center">
              <span
                className={`mb-4 flex h-14 w-14 items-center justify-center rounded-2xl text-[26px] font-bold ${
                  tileResult
                    ? "bg-tangerine-soft text-tangerine-darker"
                    : "bg-mist text-body"
                }`}
              >
                {tileResult ? "✓" : "✕"}
              </span>
              <p className="text-[16px] font-semibold">
                {t(tileResult ? "practice.writing.tilesRight" : "practice.writing.tilesWrong")}
              </p>
              <p className="mt-2 max-w-[260px] text-[14px] text-body">
                {t("practice.writing.tilesExpected", { answer: exercise.answer })}
              </p>
              {failed ? (
                <p role="alert" className="mt-3 text-[13px] text-body">
                  {t("practice.saveFailed")}
                </p>
              ) : null}
              <div className="mt-6 flex flex-wrap justify-center gap-3">
                <button
                  type="button"
                  onClick={() => {
                    setTileResult(null);
                    setPicked([]);
                    setFailed(false);
                  }}
                  className="inline-flex items-center gap-2 rounded-pill bg-tangerine-soft px-5 py-2.5 text-[14px] font-semibold text-tangerine-darker"
                >
                  <RotateIcon size={15} />
                  {t("practice.retry")}
                </button>
                <button
                  type="button"
                  onClick={next}
                  className="inline-flex items-center gap-2 rounded-pill bg-tangerine-dark px-5 py-2.5 text-[14px] font-semibold text-white shadow-cta"
                >
                  {t("practice.continue")}
                  <ArrowIcon size={15} />
                </button>
              </div>
            </div>
          ) : correction ? (
            <div>
              <div aria-live="polite" className="mb-5 flex items-center justify-between">
                <p className="eyebrow">{t("practice.writing.correctionTitle")}</p>
                <span className="text-[28px] font-bold leading-none text-tangerine-darker">
                  {correction.score}%
                </span>
              </div>
              <p className="text-[15px] leading-relaxed text-body">
                {correction.summary || correction.feedback || t("practice.writing.summaryFallback")}
              </p>
              {failed ? (
                <p role="alert" className="mt-3 text-[13px] text-body">
                  {t("practice.saveFailed")}
                </p>
              ) : null}

              {items.length > 0 ? (
                <ul className="mt-4 space-y-3">
                  {items.map((item, index) => (
                    <li key={`${item.wrong}-${index}`} className="rounded-2xl bg-mist p-4">
                      <p className="text-[15px]">
                        <span className="text-body-light line-through">{item.wrong}</span>
                        <span className="mx-2 text-body-light">→</span>
                        <span className="font-semibold text-tangerine-darker">{item.right}</span>
                      </p>
                      {item.why ? (
                        <p className="mt-1 text-[13px] leading-relaxed text-body">{item.why}</p>
                      ) : null}
                    </li>
                  ))}
                </ul>
              ) : null}

              {correction.corrected_text ? (
                <div className="mt-4 rounded-2xl border border-line bg-white p-4">
                  <p className="mb-1 text-[11px] font-semibold uppercase tracking-[0.12em] text-body-light">
                    {t("practice.writing.correctionTitle")}
                  </p>
                  <p className="text-[14px] leading-relaxed text-ink">
                    {correction.corrected_text}
                  </p>
                </div>
              ) : null}

              <div className="mt-6 flex flex-wrap gap-3">
                <button
                  type="button"
                  onClick={() => setCorrection(null)}
                  className="inline-flex items-center gap-2 rounded-pill bg-tangerine-soft px-5 py-2.5 text-[14px] font-semibold text-tangerine-darker hover:bg-tangerine-tint"
                >
                  <RotateIcon size={15} />
                  {t("practice.writing.rewrite")}
                </button>
                <button
                  type="button"
                  onClick={next}
                  className="inline-flex items-center gap-2 rounded-pill bg-tangerine-dark px-5 py-2.5 text-[14px] font-semibold text-white shadow-cta"
                >
                  {t("practice.continue")}
                  <ArrowIcon size={15} />
                </button>
              </div>
            </div>
          ) : (
            <div className="flex h-full min-h-[240px] flex-col items-center justify-center text-center">
              <span className="mb-4 flex h-14 w-14 items-center justify-center rounded-2xl bg-tangerine-soft text-tangerine">
                <CheckIcon size={26} />
              </span>
              <p className="text-[16px] font-semibold">{t("practice.writing.emptyTitle")}</p>
              <p className="mt-1 max-w-[220px] text-[14px] text-body">
                {t("practice.writing.emptyHint")}
              </p>
              {failed ? (
                <p role="status" className="mt-4 text-[13px] text-body">
                  {t("practice.writing.failed")}
                </p>
              ) : null}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
