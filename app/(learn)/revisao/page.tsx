"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { useI18n } from "@/components/LocaleProvider";
import { apiFetch, type ErrorList, type ErrorNote } from "@/lib/api";

/**
 * Caderno de erros: cada exercício errado fica aqui até ser acertado de novo
 * (ou resolvido à mão). A prática acontece na própria lição, com o exercício
 * real, para não criar um player paralelo.
 */
export default function ReviewPage() {
  const { t } = useI18n();
  const [data, setData] = useState<ErrorList | null>(null);
  const [showResolved, setShowResolved] = useState(false);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    const query = showResolved ? "?include_resolved=true" : "";
    setData(await apiFetch<ErrorList>(`/me/errors${query}`));
  }, [showResolved]);

  useEffect(() => {
    void load();
  }, [load]);

  async function resolve(note: ErrorNote) {
    setBusy(true);
    try {
      await apiFetch(`/me/errors/${note.id}/resolve`, { method: "POST" });
      await load();
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <p className="eyebrow mb-2">{t("reviewNotebook.eyebrow")}</p>
      <h1 className="text-[28px] font-bold leading-[1.12] tracking-tight sm:text-[36px]">
        {t("reviewNotebook.title")}
      </h1>
      <p className="mt-3 max-w-xl text-[15px] leading-relaxed text-body">
        {t("reviewNotebook.subtitle")}
      </p>

      <div className="mt-6 flex items-center gap-3">
        <span className="rounded-pill bg-tangerine-soft px-3 py-1 text-[12px] font-semibold text-tangerine-darker">
          {t("reviewNotebook.openCount", { count: data?.open_count ?? 0 })}
        </span>
        <button
          type="button"
          onClick={() => setShowResolved((value) => !value)}
          aria-pressed={showResolved}
          className="rounded-pill border border-line px-3 py-1 text-[12px] font-medium text-body transition hover:border-tangerine focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
        >
          {showResolved ? t("reviewNotebook.hideResolved") : t("reviewNotebook.showResolved")}
        </button>
      </div>

      {data === null ? (
        <p className="mt-8 text-sm text-body">{t("common.loading")}</p>
      ) : data.notes.length === 0 ? (
        <p className="card mt-6 p-8 text-center text-sm text-body">
          {t("reviewNotebook.empty")}
        </p>
      ) : (
        <ul className="mt-6 grid gap-3">
          {data.notes.map((note) => (
            <li key={note.id} className="card p-5">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="text-[12px] font-semibold uppercase tracking-wide text-tangerine-dark">
                  {note.unit_title} · {note.lesson_title}
                </div>
                <div className="flex items-center gap-2 text-[12px] text-body">
                  <span className="rounded-pill bg-mist px-2 py-0.5">
                    {t("reviewNotebook.wrongCount", { count: note.wrong_count })}
                  </span>
                  {note.resolved ? (
                    <span className="rounded-pill bg-tangerine-soft px-2 py-0.5 text-tangerine-darker">
                      {t("reviewNotebook.resolved")}
                    </span>
                  ) : null}
                </div>
              </div>
              <p className="mt-3 text-[15px] font-medium text-ink">
                {note.prompt || note.exercise_type}
              </p>
              <p className="mt-1 text-[14px] text-body">
                {t("reviewNotebook.answer")}:{" "}
                <span className="font-semibold text-ink">{note.answer}</span>
              </p>
              {note.last_answer ? (
                <p className="mt-1 text-[13px] text-body-light">
                  {t("reviewNotebook.yourAnswer")}:{" "}
                  <span className="line-through">{note.last_answer}</span>
                </p>
              ) : null}
              <div className="mt-4 flex flex-wrap gap-2">
                <Link
                  href={`/lesson/${note.lesson_id}`}
                  className="rounded-pill bg-tangerine px-4 py-2 text-[13px] font-semibold text-white transition hover:bg-tangerine-dark focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
                >
                  {t("reviewNotebook.practice")}
                </Link>
                {!note.resolved ? (
                  <button
                    type="button"
                    onClick={() => void resolve(note)}
                    disabled={busy}
                    className="rounded-pill border border-line px-4 py-2 text-[13px] font-medium text-body transition hover:border-tangerine disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
                  >
                    {t("reviewNotebook.markResolved")}
                  </button>
                ) : null}
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
