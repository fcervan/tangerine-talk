"use client";

import Link from "next/link";
import { useEffect, useState, useSyncExternalStore } from "react";

import {
  readConsent,
  setConsent,
  startWebVitals,
  subscribeConsent,
} from "@/lib/analytics";

import { useI18n } from "./LocaleProvider";

/**
 * Banner de opt-in do analytics.
 *
 * Sem decisão salva, pergunta; com "denied", não carrega nem envia nada. O
 * estado vem do `localStorage` via `useSyncExternalStore`, então abrir as
 * preferências em qualquer tela reabre o banner.
 */
export default function Analytics() {
  const { t } = useI18n();
  const consent = useSyncExternalStore(subscribeConsent, readConsent, () => null);
  const [mounted, setMounted] = useState(false);

  useEffect(() => setMounted(true), []);

  useEffect(() => {
    if (consent === "granted") void startWebVitals();
  }, [consent]);

  if (!mounted || consent !== null) return null;

  return (
    <div
      role="region"
      aria-label={t("analytics.ariaLabel")}
      className="fixed inset-x-3 bottom-24 z-[80] mx-auto max-w-xl rounded-2xl border border-line bg-white p-4 shadow-lift lg:bottom-6 lg:p-5"
    >
      <p className="text-[15px] font-semibold text-ink">{t("analytics.title")}</p>
      <p className="mt-1 text-[13px] leading-relaxed text-body">{t("analytics.body")}</p>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <button
          type="button"
          onClick={() => setConsent("granted")}
          className="rounded-pill bg-tangerine px-4 py-2 text-[13px] font-semibold text-white transition hover:bg-tangerine-dark focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine focus-visible:ring-offset-2"
        >
          {t("analytics.accept")}
        </button>
        <button
          type="button"
          onClick={() => setConsent("denied")}
          className="rounded-pill border border-line px-4 py-2 text-[13px] font-medium text-body transition hover:border-tangerine focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
        >
          {t("analytics.reject")}
        </button>
        <Link
          href="/privacy"
          className="ml-auto text-[13px] font-medium text-tangerine-dark underline"
        >
          {t("analytics.privacy")}
        </Link>
      </div>
    </div>
  );
}
