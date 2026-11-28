"use client";

import { useCallback, useEffect, useState } from "react";

import {
  ApiError,
  apiFetch,
  jsonBody,
  type ProviderList,
  type ProviderTestResult,
  type User,
} from "@/lib/api";
import type { TranslationKey } from "@/lib/i18n";

import { useI18n } from "./LocaleProvider";
import ModelRoutesPanel, { type ModelRoutesValue } from "./ModelRoutesPanel";

const EMPTY_ROUTES = {
  provider_keys: [],
  model_routes: { routes: { text: [], stt: [], tts: [], image: [] } },
};

export default function ProvidersPanel() {
  const { t, locale } = useI18n();
  const [data, setData] = useState<ProviderList | null>(null);
  const [language, setLanguage] = useState("pt-BR");
  const [value, setValue] = useState<ModelRoutesValue>(EMPTY_ROUTES);
  const [busy, setBusy] = useState(false);
  const [testing, setTesting] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [results, setResults] = useState<Record<string, ProviderTestResult>>({});

  const handleValue = useCallback((next: ModelRoutesValue) => {
    setValue(next);
  }, []);

  async function reload() {
    const next = await apiFetch<ProviderList>("/me/providers");
    setData(next);
  }

  useEffect(() => {
    let active = true;
    apiFetch<ProviderList>("/me/providers")
      .then((value) => {
        if (active) setData(value);
      })
      .catch(() => {
        if (active) setError(t("providers.errors.generic"));
      });
    apiFetch<User>("/me")
      .then((value) => {
        if (active && value.target_language) setLanguage(value.target_language);
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [t]);

  async function save() {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      for (const key of value.provider_keys) {
        const existing = data?.items.some((item) => item.provider === key.provider);
        if (existing) {
          await apiFetch(`/me/providers/${key.provider}`, {
            method: "PATCH",
            body: jsonBody({ api_key: key.api_key }),
          });
        } else {
          await apiFetch("/me/providers", {
            method: "POST",
            body: jsonBody({ provider: key.provider, api_key: key.api_key }),
          });
        }
      }
      await apiFetch("/me/providers/routes", {
        method: "PUT",
        body: jsonBody(value.model_routes),
      });
      await reload();
      setNotice(t("providers.routesSaved"));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t("providers.errors.generic"));
    } finally {
      setBusy(false);
    }
  }

  async function testCredential(provider: string) {
    setTesting(provider);
    setError(null);
    try {
      const result = await apiFetch<ProviderTestResult>(
        `/me/providers/${provider}/test`,
        { method: "POST" },
      );
      setResults((current) => ({ ...current, [provider]: result }));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t("providers.errors.generic"));
    } finally {
      setTesting("");
    }
  }

  async function toggle(provider: string, isActive: boolean) {
    setError(null);
    try {
      await apiFetch(`/me/providers/${provider}`, {
        method: "PATCH",
        body: jsonBody({ is_active: !isActive }),
      });
      await reload();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t("providers.errors.generic"));
    }
  }

  async function remove(provider: string) {
    setError(null);
    try {
      await apiFetch(`/me/providers/${provider}`, { method: "DELETE" });
      setResults((current) => {
        const next = { ...current };
        delete next[provider];
        return next;
      });
      await reload();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t("providers.errors.generic"));
    }
  }

  const secondaryClass =
    "rounded-pill border border-line px-4 py-2 text-xs font-medium text-body transition " +
    "hover:border-tangerine focus-visible:outline-none focus-visible:ring-2 " +
    "focus-visible:ring-tangerine";

  return (
    <>
      <p className="eyebrow">Tangerine Talk</p>
      <h1 className="h2 mt-2">{t("providers.title")}</h1>
      <p className="mt-3 text-sm text-body">{t("providers.subtitle")}</p>
      <p className="mt-1 text-xs text-body">{t("providers.privacy")}</p>

      {error && (
        <p role="alert" className="mt-5 rounded-xl bg-red-50 px-4 py-3 text-sm text-red-700">
          {error}
        </p>
      )}
      {notice && (
        <p
          role="status"
          className="mt-5 rounded-xl bg-emerald-50 px-4 py-3 text-sm text-emerald-700"
        >
          {notice}
        </p>
      )}

      {data === null ? (
        <p className="mt-8 text-sm text-body">{t("common.loading")}</p>
      ) : (
        <>
          {data.offline_mode && (
            <p className="mt-5 rounded-xl bg-tangerine-soft px-4 py-3 text-sm text-ink">
              {t("providers.offline")}
            </p>
          )}

          <section className="mt-8">
            <h2 className="text-lg font-semibold text-ink">{t("providers.routesTitle")}</h2>
            <p className="mt-1 text-sm text-body">{t("providers.routesHelp")}</p>
            <div className="mt-5">
              <ModelRoutesPanel
                mode="manage"
                language={language}
                data={data}
                onValue={handleValue}
              />
            </div>
            <div className="mt-5">
              <button
                type="button"
                onClick={() => void save()}
                disabled={busy}
                className="rounded-pill bg-tangerine px-5 py-2.5 text-sm font-semibold text-white shadow-cta transition hover:bg-tangerine-dark disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine focus-visible:ring-offset-2"
              >
                {busy ? t("providers.saving") : t("providers.saveRoutes")}
              </button>
            </div>
          </section>

          <section className="mt-10">
            <h2 className="text-lg font-semibold text-ink">
              {t("providers.configuredTitle")}
            </h2>
            {data.items.length === 0 ? (
              <p className="mt-4 text-sm text-body">{t("providers.empty")}</p>
            ) : (
              <ul className="mt-4 grid gap-4">
                {data.items.map((row) => {
                  const result = results[row.provider];
                  return (
                    <li key={row.id} className="card p-5 sm:p-6">
                      <div className="flex flex-wrap items-start justify-between gap-3">
                        <div>
                          <p className="font-semibold text-ink">
                            {row.label}
                            <span
                              className={`ml-2 rounded-pill px-2 py-0.5 text-[11px] font-medium ${
                                row.is_active
                                  ? "bg-emerald-50 text-emerald-700"
                                  : "bg-mist text-body"
                              }`}
                            >
                              {t(row.is_active ? "providers.active" : "providers.inactive")}
                            </span>
                          </p>
                          <p className="mt-1 text-xs text-body">
                            {row.key_hint ?? `${t("providers.baseUrl")}: ${row.base_url}`} ·{" "}
                            {row.model}
                          </p>
                          <p className="mt-1 text-xs text-body">
                            {t("providers.lastTested")}:{" "}
                            {row.last_tested_at
                              ? new Intl.DateTimeFormat(locale).format(new Date(row.last_tested_at))
                              : t("providers.neverTested")}
                          </p>
                        </div>
                        <div className="flex flex-wrap gap-2">
                          <button
                            type="button"
                            onClick={() => void testCredential(row.provider)}
                            disabled={testing === row.provider}
                            className={secondaryClass}
                          >
                            {testing === row.provider
                              ? t("providers.testing")
                              : t("providers.test")}
                          </button>
                          <button
                            type="button"
                            onClick={() => void toggle(row.provider, row.is_active)}
                            className={secondaryClass}
                          >
                            {t(row.is_active ? "providers.deactivate" : "providers.activate")}
                          </button>
                          <button
                            type="button"
                            onClick={() => void remove(row.provider)}
                            className={secondaryClass}
                          >
                            {t("providers.remove")}
                          </button>
                        </div>
                      </div>
                      {result && (
                        <p
                          aria-live="polite"
                          className={`mt-3 text-xs ${result.ok ? "text-emerald-700" : "text-red-700"}`}
                        >
                          {t(`providers.status.${result.status}` as TranslationKey)}
                        </p>
                      )}
                    </li>
                  );
                })}
              </ul>
            )}
          </section>
        </>
      )}
    </>
  );
}
