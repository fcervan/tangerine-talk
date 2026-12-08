"use client";

import { useCallback, useEffect, useState } from "react";

import { apiFetch, type ContentSummary } from "@/lib/api";

import { useI18n } from "./LocaleProvider";

/**
 * Painel de conteúdo oficial, só para o `owner`.
 *
 * O conteúdo vive no seed do código; aqui dá para ver a cobertura por idioma
 * e reaplicar o seed (idempotente) depois de atualizar o projeto.
 */
export default function AdminContent() {
  const { t } = useI18n();
  const [summary, setSummary] = useState<ContentSummary | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setSummary(await apiFetch<ContentSummary>("/admin/content/summary"));
    } catch {
      setNotice(t("adminContent.error"));
    }
  }, [t]);

  useEffect(() => {
    void load();
  }, [load]);

  async function applySeed() {
    setBusy(true);
    setNotice(null);
    try {
      const result = await apiFetch<{ counts: Record<string, number> }>(
        "/admin/content/seed",
        { method: "POST" },
      );
      const created = Object.values(result.counts).reduce((sum, value) => sum + value, 0);
      setNotice(
        created === 0
          ? t("adminContent.upToDate")
          : t("adminContent.seeded", { count: created }),
      );
      await load();
    } catch {
      setNotice(t("adminContent.error"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="mt-10">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-ink">{t("adminContent.title")}</h2>
          <p className="mt-1 text-xs text-body">{t("adminContent.subtitle")}</p>
        </div>
        <button
          type="button"
          onClick={() => void applySeed()}
          disabled={busy}
          className="rounded-pill bg-tangerine-soft px-4 py-2 text-sm font-semibold text-tangerine-darker transition hover:bg-tangerine-tint disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
        >
          {busy ? t("adminContent.applying") : t("adminContent.applySeed")}
        </button>
      </div>
      {notice ? (
        <p aria-live="polite" className="mt-2 text-xs text-body">
          {notice}
        </p>
      ) : null}

      {summary ? (
        <div className="card mt-4 overflow-x-auto p-0">
          <table className="w-full text-left text-sm">
            <caption className="sr-only">{t("adminContent.title")}</caption>
            <thead className="border-b border-line text-xs uppercase tracking-wide text-body">
              <tr>
                <th scope="col" className="px-4 py-3">{t("adminContent.language")}</th>
                <th scope="col" className="px-4 py-3">{t("adminContent.units")}</th>
                <th scope="col" className="px-4 py-3">{t("adminContent.lessons")}</th>
                <th scope="col" className="px-4 py-3">{t("adminContent.items")}</th>
                <th scope="col" className="px-4 py-3">{t("adminContent.exercises")}</th>
              </tr>
            </thead>
            <tbody>
              {summary.languages.map((row) => (
                <tr key={row.target_language} className="border-b border-line last:border-0">
                  <td className="px-4 py-2.5 font-medium text-ink">{row.target_language}</td>
                  <td className="px-4 py-2.5 text-body">{row.units}</td>
                  <td className="px-4 py-2.5 text-body">{row.lessons}</td>
                  <td className="px-4 py-2.5 text-body">{row.items}</td>
                  <td className="px-4 py-2.5 text-body">{row.exercises}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </section>
  );
}
