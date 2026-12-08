"use client";

/**
 * Consentimento e coleta de Web Vitals.
 *
 * Nada é enviado antes do aceite explícito. O que sai é anônimo: nome da
 * métrica, valor, classificação e rota (sem query string). Sem cookies, IP,
 * user-agent ou identificador de usuário — o `lib/api.ts` nem é usado aqui.
 */

export type AnalyticsConsent = "granted" | "denied";

const STORAGE_KEY = "tt_analytics_consent_v1";
const CHANGE_EVENT = "tt:analytics-consent";

export function readConsent(): AnalyticsConsent | null {
  if (typeof window === "undefined") return null;
  try {
    const value = window.localStorage.getItem(STORAGE_KEY);
    return value === "granted" || value === "denied" ? value : null;
  } catch {
    return null;
  }
}

function notify() {
  window.dispatchEvent(new Event(CHANGE_EVENT));
}

export function setConsent(consent: AnalyticsConsent): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, consent);
  } finally {
    notify();
  }
}

/** Volta ao estado "sem decisão": o banner aparece de novo. */
export function clearConsent(): void {
  try {
    window.localStorage.removeItem(STORAGE_KEY);
  } finally {
    notify();
  }
}

export function subscribeConsent(listener: () => void): () => void {
  window.addEventListener(CHANGE_EVENT, listener);
  window.addEventListener("storage", listener);
  return () => {
    window.removeEventListener(CHANGE_EVENT, listener);
    window.removeEventListener("storage", listener);
  };
}

interface VitalPayload {
  name: string;
  value: number;
  rating: string;
}

function sendVital(metric: VitalPayload): void {
  const body = JSON.stringify({
    metric: metric.name,
    value: metric.value,
    rating: metric.rating,
    path: window.location.pathname,
  });
  const blob = new Blob([body], { type: "application/json" });
  if (navigator.sendBeacon?.("/api/analytics/vitals", blob)) return;
  void fetch("/api/analytics/vitals", {
    method: "POST",
    body,
    headers: { "Content-Type": "application/json" },
    keepalive: true,
  }).catch(() => undefined);
}

let started = false;

/**
 * Liga os observadores de LCP/INP/CLS/FCP/TTFB.
 *
 * A biblioteca `web-vitals` é importada sob demanda: quem recusa o banner (o
 * padrão) não baixa nada. `started` evita registros duplicados em HMR.
 */
export async function startWebVitals(): Promise<void> {
  if (started || typeof window === "undefined" || readConsent() !== "granted") {
    return;
  }
  started = true;
  const vitals = await import("web-vitals");
  vitals.onCLS(sendVital);
  vitals.onFCP(sendVital);
  vitals.onINP(sendVital);
  vitals.onLCP(sendVital);
  vitals.onTTFB(sendVital);
}
