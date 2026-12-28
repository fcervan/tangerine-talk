"use client";

import { useEffect, useState } from "react";

import {
  ApiError,
  apiFetch,
  jsonBody,
  type UserLanguages,
} from "@/lib/api";
import { languageName, type TranslationKey } from "@/lib/i18n";

import { useDashboard } from "./app/DashboardProvider";
import { useI18n } from "./LocaleProvider";

const LEVELS = ["ZERO", "A1", "A2", "B1", "B2", "C1", "C2"] as const;

const STATUS_KEY: Record<string, TranslationKey> = {
  queued: "app.generationQueued",
  planning: "app.generationPlanning",
  generating: "app.generationGenerating",
  validating: "app.generationValidating",
  ready: "app.generationReady",
  partial: "app.generationPartial",
  failed: "app.generationFailed",
  cancelled: "app.generationCancelled",
};

export default function LanguagesPanel() {
  const { t, locale } = useI18n();
  const { reload } = useDashboard();
  const [data, setData] = useState<UserLanguages | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [adding, setAdding] = useState<string | null>(null);
  const [level, setLevel] = useState<string>("ZERO");

  useEffect(() => {
    let active = true;
    apiFetch<UserLanguages>("/me/languages")
      .then((next) => {
        if (active) setData(next);
      })
      .catch(() => {
        if (active) setError(t("common.genericError"));
      });
    return () => {
      active = false;
    };
  }, [t]);

  const enabledCount = data?.languages.filter((item) => item.enabled).length ?? 0;

  function startAdd(code: string) {
    setError(null);
    setNotice(null);
    setAdding(code);
    setLevel(data?.default_level ?? "ZERO");
  }

  async function confirmAdd() {
    if (!adding) return;
    setBusy(adding);
    setError(null);
    setNotice(null);
    try {
      const next = await apiFetch<UserLanguages>("/me/languages", {
        method: "POST",
        body: jsonBody({ language: adding, level }),
      });
      setData(next);
      setAdding(null);
      setNotice(t("languages.added"));
      await reload();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t("common.genericError"));
    } finally {
      setBusy(null);
    }
  }

  async function disable(code: string) {
    setBusy(code);
    setError(null);
    setNotice(null);
    try {
      const next = await apiFetch<UserLanguages>(
        `/me/languages/${encodeURIComponent(code)}`,
        { method: "DELETE" },
      );
      setData(next);
      setNotice(t("languages.removed"));
      await reload();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t("common.genericError"));
    } finally {
      setBusy(null);
    }
  }

  async function setActive(code: string) {
    setBusy(code);
    setError(null);
    setNotice(null);
    try {
      await apiFetch("/me", {
        method: "PATCH",
        body: jsonBody({ target_language: code }),
      });
      setData(await apiFetch<UserLanguages>("/me/languages"));
      setNotice(t("languages.activeChanged"));
      await reload();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t("common.genericError"));
    } finally {
      setBusy(null);
    }
  }

  const levelLabel = (value: string) =>
    t(`onboarding.levels.${value}` as TranslationKey);
  const levelHint = (value: string) =>
    t(`onboarding.levelHints.${value}` as TranslationKey);

  return (
    <>
      <p className="eyebrow">Tangerine Talk</p>
      <h1 className="h2 mt-2">{t("languages.title")}</h1>
      <p className="mt-3 max-w-2xl text-sm text-body">{t("languages.subtitle")}</p>
      <p className="mt-2 max-w-2xl text-xs text-body">{t("languages.help")}</p>

      {notice ? (
        <p
          role="status"
          className="mt-5 rounded-xl bg-tangerine-soft px-4 py-3 text-sm text-tangerine-darker"
        >
          {notice}
        </p>
      ) : null}
      {error ? (
        <p role="alert" className="mt-5 rounded-xl bg-red-50 px-4 py-3 text-sm text-red-700">
          {error}
        </p>
      ) : null}

      {data === null ? (
        <p className="mt-8 text-sm text-body">{t("common.loading")}</p>
      ) : (
        <section className="mt-8 grid gap-4" aria-label={t("languages.title")}>
          {data.languages.map((item) => {
            const isAdding = adding === item.code;
            const isBusy = busy === item.code;
            const name = languageName(locale, item.code);
            const statusKey = item.program_status
              ? STATUS_KEY[item.program_status]
              : undefined;
            return (
              <article key={item.code} className="card p-5 sm:p-6">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <h2 className="flex flex-wrap items-center gap-2 text-lg font-semibold text-ink">
                      {name}
                      <span className="rounded-pill bg-mist px-2 py-0.5 text-[11px] font-medium text-body">
                        {item.code}
                      </span>
                      {item.enabled && item.active ? (
                        <span className="rounded-pill bg-tangerine-tint px-2 py-0.5 text-[11px] font-semibold text-tangerine-darker">
                          {t("languages.activeBadge")}
                        </span>
                      ) : null}
                    </h2>
                    {item.enabled ? (
                      <p className="mt-1 text-xs text-body">
                        {t("languages.levelLabel")}:{" "}
                        {item.level ? levelLabel(item.level) : t("languages.noProgram")}
                        {statusKey ? ` · ${t(statusKey)}` : ""}
                      </p>
                    ) : null}
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {!item.enabled ? (
                      <button
                        type="button"
                        onClick={() => startAdd(item.code)}
                        disabled={busy !== null}
                        className="rounded-pill bg-tangerine px-4 py-2 text-xs font-semibold text-white transition hover:bg-tangerine-dark focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine disabled:opacity-60"
                      >
                        {t("languages.enable")}
                      </button>
                    ) : (
                      <>
                        {!item.active ? (
                          <button
                            type="button"
                            onClick={() => void setActive(item.code)}
                            disabled={isBusy || busy !== null}
                            className="rounded-pill border border-line px-4 py-2 text-xs font-medium text-body transition hover:border-tangerine focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine disabled:opacity-60"
                          >
                            {t("languages.setActive")}
                          </button>
                        ) : null}
                        <button
                          type="button"
                          onClick={() => void disable(item.code)}
                          disabled={isBusy || busy !== null || enabledCount <= 1}
                          title={
                            enabledCount <= 1 ? t("languages.lastLanguage") : undefined
                          }
                          className="rounded-pill border border-line px-4 py-2 text-xs font-medium text-body transition hover:border-tangerine focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine disabled:opacity-40"
                        >
                          {isBusy ? t("common.loading") : t("languages.disable")}
                        </button>
                      </>
                    )}
                  </div>
                </div>

                {isAdding ? (
                  <div className="mt-5 rounded-2xl bg-tangerine-soft p-4">
                    <h3 className="text-sm font-semibold text-ink">
                      {t("languages.chooseLevel", { language: name })}
                    </h3>
                    <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-2">
                      {LEVELS.map((value) => (
                        <button
                          key={value}
                          type="button"
                          aria-pressed={level === value}
                          onClick={() => setLevel(value)}
                          className={`rounded-2xl border p-3 text-left transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine ${
                            level === value
                              ? "border-tangerine bg-white"
                              : "border-line bg-white/70 hover:border-tangerine"
                          }`}
                        >
                          <span className="block text-sm font-semibold text-ink">
                            {levelLabel(value)}
                          </span>
                          <span className="mt-0.5 block text-xs text-body">
                            {levelHint(value)}
                          </span>
                        </button>
                      ))}
                    </div>
                    <div className="mt-4 flex flex-wrap justify-end gap-2">
                      <button
                        type="button"
                        onClick={() => setAdding(null)}
                        disabled={busy !== null}
                        className="rounded-pill border border-line bg-white px-4 py-2 text-xs font-medium text-body transition hover:border-tangerine focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine disabled:opacity-60"
                      >
                        {t("common.cancel")}
                      </button>
                      <button
                        type="button"
                        onClick={() => void confirmAdd()}
                        disabled={busy !== null}
                        className="rounded-pill bg-tangerine px-4 py-2 text-xs font-semibold text-white transition hover:bg-tangerine-dark focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine disabled:opacity-60"
                      >
                        {busy === item.code ? t("languages.adding") : t("languages.confirmAdd")}
                      </button>
                    </div>
                  </div>
                ) : null}
              </article>
            );
          })}
        </section>
      )}
    </>
  );
}
