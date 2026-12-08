"use client";

import { useSyncExternalStore } from "react";

import { clearConsent, readConsent, subscribeConsent } from "@/lib/analytics";

const LABEL = {
  granted: "aceita",
  denied: "recusada",
} as const;

/** Mostra o estado atual e permite reabrir o banner de consentimento. */
export default function ConsentPreferences() {
  const consent = useSyncExternalStore(subscribeConsent, readConsent, () => null);
  const status =
    consent === "granted" || consent === "denied"
      ? LABEL[consent]
      : "ainda não decidida";

  return (
    <div className="mt-4 flex flex-col gap-3 rounded-2xl bg-mist p-4 sm:flex-row sm:items-center sm:justify-between">
      <p className="text-sm text-body">
        Medição de performance: <strong className="text-ink">{status}</strong>.
      </p>
      <button
        type="button"
        onClick={clearConsent}
        className="self-start rounded-pill border border-line bg-white px-4 py-2 text-[13px] font-medium text-body transition hover:border-tangerine focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine sm:self-auto"
      >
        Revisar preferência
      </button>
    </div>
  );
}
