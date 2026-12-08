"use client";

import { useEffect, useState } from "react";

import { useI18n } from "@/components/LocaleProvider";
import { apiFetch, jsonBody, type PlacementQuestion, type PlacementResult } from "@/lib/api";

/**
 * Nivelamento curto: perguntas de escolha do seed, de A1 a C2. O resultado
 * grava o nível no perfil e a pessoa vê a estimativa na hora.
 */
export default function PlacementPage() {
  const { t } = useI18n();
  const [questions, setQuestions] = useState<PlacementQuestion[] | null>(null);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [result, setResult] = useState<PlacementResult | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let active = true;
    apiFetch<PlacementQuestion[]>("/placement")
      .then((data) => {
        if (active) setQuestions(data);
      })
      .catch(() => {
        if (active) setQuestions([]);
      });
    return () => {
      active = false;
    };
  }, []);

  const answered = questions?.filter((q) => answers[q.exercise_id]).length ?? 0;

  async function submit() {
    if (!questions) return;
    setBusy(true);
    try {
      const payload = questions
        .filter((q) => answers[q.exercise_id])
        .map((q) => ({ exercise_id: q.exercise_id, answer: answers[q.exercise_id] }));
      setResult(await apiFetch<PlacementResult>("/placement", {
        method: "POST",
        body: jsonBody({ answers: payload }),
      }));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <p className="eyebrow mb-2">{t("placementPage.eyebrow")}</p>
      <h1 className="text-[28px] font-bold leading-[1.12] tracking-tight sm:text-[36px]">
        {t("placementPage.title")}
      </h1>
      <p className="mt-3 max-w-xl text-[15px] leading-relaxed text-body">
        {t("placementPage.subtitle")}
      </p>

      {result ? (
        <div className="card mt-6 p-6">
          <p className="text-[13px] font-semibold uppercase tracking-wide text-body">
            {t("placementPage.result")}
          </p>
          <p className="mt-1 text-[40px] font-bold leading-none text-tangerine-darker">
            {result.level}
          </p>
          <p className="mt-2 text-[14px] text-body">
            {t("placementPage.score", { correct: result.correct, total: result.total })}
          </p>
          <p className="mt-3 text-[13px] text-body">{t("placementPage.applied")}</p>
        </div>
      ) : questions === null ? (
        <p className="mt-8 text-sm text-body">{t("common.loading")}</p>
      ) : questions.length === 0 ? (
        <p className="card mt-6 p-8 text-center text-sm text-body">
          {t("placementPage.empty")}
        </p>
      ) : (
        <>
          <ol className="mt-6 space-y-4">
            {questions.map((question, index) => (
              <li key={question.exercise_id} className="card p-5">
                <div className="flex items-center justify-between text-[12px]">
                  <span className="font-semibold uppercase tracking-wide text-tangerine-dark">
                    {index + 1} · {question.level}
                  </span>
                </div>
                <p className="mt-2 text-[15px] font-medium text-ink">{question.prompt}</p>
                <div className="mt-3 flex flex-wrap gap-2">
                  {question.options.map((option) => {
                    const chosen = answers[question.exercise_id] === option;
                    return (
                      <button
                        key={option}
                        type="button"
                        onClick={() =>
                          setAnswers((current) => ({
                            ...current,
                            [question.exercise_id]: option,
                          }))
                        }
                        aria-pressed={chosen}
                        className={`rounded-pill border px-4 py-2 text-[14px] font-medium transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine ${
                          chosen
                            ? "border-tangerine bg-tangerine text-white"
                            : "border-line bg-white text-ink hover:border-tangerine"
                        }`}
                      >
                        {option}
                      </button>
                    );
                  })}
                </div>
              </li>
            ))}
          </ol>
          <button
            type="button"
            onClick={() => void submit()}
            disabled={busy || answered === 0}
            className="mt-5 rounded-pill bg-tangerine px-6 py-3 text-[15px] font-semibold text-white shadow-cta transition hover:bg-tangerine-dark disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
          >
            {busy ? t("placementPage.submitting") : t("placementPage.submit")}
          </button>
        </>
      )}
    </div>
  );
}
