"use client";

import { useEffect, useRef, useState } from "react";

import { apiFetch, type LearningProgram, type ProviderList } from "@/lib/api";
import type { TranslationKey } from "@/lib/i18n";

import { useI18n } from "./LocaleProvider";

const PENDING = new Set(["queued", "planning", "generating", "validating"]);
const POLL_MS = 4000;

function statusKey(status: string): TranslationKey {
  switch (status) {
    case "planning":
      return "app.generationPlanning";
    case "generating":
      return "app.generationGenerating";
    case "validating":
      return "app.generationValidating";
    case "ready":
      return "app.generationReady";
    case "partial":
      return "app.generationPartial";
    case "failed":
      return "app.generationFailed";
    case "cancelled":
      return "app.generationCancelled";
    default:
      return "app.generationQueued";
  }
}

/** O erro é de credencial? Aí o caminho é reconfigurar o provedor. */
function needsProviderFix(error: string | null): boolean {
  if (!error) return false;
  const text = error.toLowerCase();
  return (
    text.includes("chave") ||
    text.includes("key") ||
    text.includes("credencial") ||
    text.includes("provedor")
  );
}

export default function ProgramProgress({
  onPendingChange,
  onFinished,
  className = "mt-6",
}: {
  /** Avisa a home se há programa em fila/gerando (para o estado da trilha). */
  onPendingChange?: (pending: boolean) => void;
  /** Chamado quando o último programa pendente termina (sucesso ou falha). */
  onFinished?: () => void;
  className?: string;
} = {}) {
  const { t } = useI18n();
  const [programs, setPrograms] = useState<LearningProgram[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [tick, setTick] = useState(0);
  const [providerLabels, setProviderLabels] = useState<Record<string, string>>({});
  // Callbacks em ref: mudar a props não reinicia o polling.
  const callbacks = useRef({ onPendingChange, onFinished, pending: false });
  callbacks.current.onPendingChange = onPendingChange;
  callbacks.current.onFinished = onFinished;

  useEffect(() => {
    let active = true;
    apiFetch<ProviderList>("/me/providers")
      .then((data) => {
        if (!active) return;
        const labels: Record<string, string> = {};
        for (const item of data.catalog) labels[item.slug] = item.label;
        setProviderLabels(labels);
      })
      .catch(() => {
        // Sem catálogo a UI mostra o slug do provedor.
      });
    return () => {
      active = false;
    };
  }, []);

  const providerLabel = (slug: string) => providerLabels[slug] ?? slug;

  useEffect(() => {
    let active = true;
    let timer: number | undefined;

    async function load() {
      try {
        const data = await apiFetch<LearningProgram[]>("/me/programs");
        if (!active) return;
        setPrograms(data);
        const pending = data.some((program) => PENDING.has(program.status));
        if (callbacks.current.pending && !pending) {
          callbacks.current.onFinished?.();
        }
        if (callbacks.current.pending !== pending) {
          callbacks.current.pending = pending;
          callbacks.current.onPendingChange?.(pending);
        }
        if (pending) {
          timer = window.setTimeout(() => void load(), POLL_MS);
        }
      } catch {
        if (!active) return;
        setPrograms([]);
        if (callbacks.current.pending) {
          callbacks.current.pending = false;
          callbacks.current.onPendingChange?.(false);
        }
      }
    }

    void load();
    return () => {
      active = false;
      if (timer) window.clearTimeout(timer);
    };
  }, [tick]);

  async function act(program: LearningProgram, action: "retry" | "cancel") {
    setBusy(true);
    setActionError(null);
    try {
      await apiFetch<LearningProgram>(`/me/programs/${program.id}/${action}`, {
        method: "POST",
      });
      setTick((value) => value + 1);
    } catch (error) {
      setActionError(error instanceof Error ? error.message : t("app.generationActionFailed"));
    } finally {
      setBusy(false);
    }
  }

  if (!programs || programs.length === 0) return null;

  return (
    <section className={`card p-6 sm:p-8 ${className}`.trim()}>
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-lg font-semibold text-ink">{t("app.generationTitle")}</h2>
        <p className="text-xs text-body">{t("app.generationHelp")}</p>
      </div>

      <ul className="mt-5 space-y-5">
        {programs
          .filter((program) => program.is_active || PENDING.has(program.status))
          .map((program) => {
            const pending = PENDING.has(program.status);
            const label =
              pending && program.job?.current_label
                ? program.job.current_label
                : t(statusKey(program.status));
            return (
              <li key={program.id}>
                <div className="flex flex-wrap items-baseline justify-between gap-2 text-sm">
                  <span className="font-semibold text-ink">
                    {t(`language.${program.target_language}` as TranslationKey)}
                    <span className="ml-2 font-normal text-body">
                      {t(`onboarding.levels.${program.level}` as TranslationKey)}
                    </span>
                  </span>
                  <span className={pending ? "text-tangerine-dark" : "text-body"}>
                    {label}
                  </span>
                </div>

                {program.provider_chain.length > 0 ? (
                  <p className="mt-1 text-xs text-body">
                    {program.job?.last_provider
                      ? t(
                          pending
                            ? "app.generationProviderNow"
                            : "app.generationProviderLast",
                          {
                            provider: providerLabel(program.job.last_provider),
                            model: program.job.last_model ?? "",
                          },
                        )
                      : t("app.generationProviderPlanned", {
                          provider: providerLabel(program.provider_chain[0].provider),
                          model: program.provider_chain[0].model,
                        })}
                    {program.provider_chain.length > 1 ? (
                      <>
                        {" · "}
                        {t("app.generationFallback", {
                          chain: program.provider_chain
                            .slice(1)
                            .map(
                              (entry) =>
                                `${providerLabel(entry.provider)} (${entry.model})`,
                            )
                            .join(" → "),
                        })}
                      </>
                    ) : null}
                  </p>
                ) : null}

                <div
                  className="mt-2 h-2 w-full overflow-hidden rounded-full bg-mist"
                  role="progressbar"
                  aria-valuemin={0}
                  aria-valuemax={100}
                  aria-valuenow={program.percent}
                  aria-label={t("app.generationTitle")}
                >
                  <div
                    className={`h-full rounded-full transition-all ${
                      program.status === "failed" ? "bg-red-400" : "bg-tangerine"
                    }`}
                    style={{ width: `${program.percent}%` }}
                  />
                </div>

                <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-xs text-body">
                  <span>
                    {t("app.generationLessons", {
                      done: program.generated.lessons,
                      total: program.totals.lessons,
                    })}
                    {" · "}
                    {t("app.generationExercises", {
                      done: program.generated.exercises,
                      total: program.totals.exercises,
                    })}
                  </span>
                  <span className="flex gap-2">
                    {pending ? (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void act(program, "cancel")}
                        className="rounded-pill border border-line px-3 py-1 font-medium text-body transition hover:border-tangerine disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
                      >
                        {t("app.generationCancel")}
                      </button>
                    ) : null}
                    {program.status === "failed" ||
                    program.status === "cancelled" ||
                    program.status === "partial" ? (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void act(program, "retry")}
                        className="rounded-pill bg-tangerine px-3 py-1 font-semibold text-white transition hover:bg-tangerine-dark disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
                      >
                        {t("app.generationRetry")}
                      </button>
                    ) : null}
                    {needsProviderFix(program.error) ? (
                      <a
                        href="/providers"
                        className="rounded-pill border border-line px-3 py-1 font-medium text-body transition hover:border-tangerine focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
                      >
                        {t("app.generationFixProvider")}
                      </a>
                    ) : null}
                    {program.status === "ready" || program.status === "partial" ? (
                      <a
                        href="/curriculum"
                        className="rounded-pill border border-line px-3 py-1 font-medium text-body transition hover:border-tangerine focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
                      >
                        {t("app.generationOpen")}
                      </a>
                    ) : null}
                  </span>
                </div>

                {program.error ? (
                  <p role="alert" className="mt-2 text-xs text-red-700">
                    {program.error}
                  </p>
                ) : null}
              </li>
            );
          })}
      </ul>

      {actionError ? (
        <p role="alert" className="mt-4 text-xs text-red-700">
          {actionError}
        </p>
      ) : null}
    </section>
  );
}
