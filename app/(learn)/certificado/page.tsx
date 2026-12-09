"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { useI18n } from "@/components/LocaleProvider";
import {
  apiFetch,
  jsonBody,
  type Certificate,
  type CertificateList,
} from "@/lib/api";
import { languageName } from "@/lib/i18n";

import { useDashboard } from "@/components/app/DashboardProvider";

/** Certificados por nível concluído, com versão imprimível. */
export default function CertificatePage() {
  const { t, locale } = useI18n();
  const { dashboard } = useDashboard();
  const [data, setData] = useState<CertificateList | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setData(await apiFetch<CertificateList>("/me/certificates"));
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function issue(language: string, level: string) {
    setBusy(true);
    try {
      await apiFetch<Certificate>("/me/certificates", {
        method: "POST",
        body: jsonBody({ language, level }),
      });
      await load();
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <p className="eyebrow mb-2">{t("certificates.eyebrow")}</p>
      <h1 className="text-[28px] font-bold leading-[1.12] tracking-tight sm:text-[36px]">
        {t("certificates.title")}
      </h1>
      <p className="mt-3 max-w-xl text-[15px] leading-relaxed text-body">
        {t("certificates.subtitle")}
      </p>

      {data === null ? (
        <p className="mt-8 text-sm text-body">{t("common.loading")}</p>
      ) : (
        <>
          <section className="mt-8">
            <h2 className="text-[16px] font-semibold text-ink">
              {t("certificates.available")}
            </h2>
            {data.available.length === 0 ? (
              <p className="mt-2 text-sm text-body">{t("certificates.noneAvailable")}</p>
            ) : (
              <ul className="mt-3 grid gap-2">
                {data.available.map((item) => {
                  const existing = data.earned.find(
                    (row) =>
                      row.language === item.language && row.level === item.level,
                  );
                  return (
                    <li
                      key={`${item.language}-${item.level}`}
                      className="flex flex-wrap items-center gap-3 rounded-2xl bg-mist px-4 py-3"
                    >
                      <span className="text-[14px] font-medium text-ink">
                        {languageName(locale, item.language)} · {item.level}
                      </span>
                      {existing ? (
                        <span className="rounded-pill bg-tangerine-soft px-2 py-0.5 text-[11px] font-semibold text-tangerine-darker">
                          {t("certificates.issued")}
                        </span>
                      ) : (
                        <button
                          type="button"
                          onClick={() => void issue(item.language, item.level)}
                          disabled={busy}
                          className="ml-auto rounded-pill bg-tangerine px-4 py-2 text-[13px] font-semibold text-white transition hover:bg-tangerine-dark disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
                        >
                          {t("certificates.issue")}
                        </button>
                      )}
                    </li>
                  );
                })}
              </ul>
            )}
          </section>

          <section className="mt-10">
            <h2 className="text-[16px] font-semibold text-ink">
              {t("certificates.earned")}
            </h2>
            {data.earned.length === 0 ? (
              <p className="mt-2 text-sm text-body">{t("certificates.noneEarned")}</p>
            ) : (
              <ul className="mt-3 space-y-6">
                {data.earned.map((certificate) => (
                  <li key={certificate.id}>
                    <article className="certificate card relative overflow-hidden p-8 text-center sm:p-12">
                      <div className="pointer-events-none absolute inset-3 rounded-[20px] border border-tangerine-tint" />
                      <p className="text-[11px] font-semibold uppercase tracking-[0.2em] text-tangerine-dark">
                        {t("certificates.brand")}
                      </p>
                      <h3 className="mt-4 text-[24px] font-bold leading-tight text-ink sm:text-[32px]">
                        {t("certificates.headline")}
                      </h3>
                      <p className="mt-4 text-[14px] text-body">
                        {t("certificates.conferredTo")}
                      </p>
                      <p className="mt-1 text-[24px] font-semibold text-ink">
                        {dashboard?.user_name ?? "—"}
                      </p>
                      <p className="mt-4 text-[15px] text-body">
                        {t("certificates.forLevel", {
                          level: certificate.level,
                          language: languageName(locale, certificate.language),
                        })}
                      </p>
                      <p className="mt-1 text-[13px] text-body-light">
                        {new Date(certificate.issued_at).toLocaleDateString(locale, {
                          day: "2-digit",
                          month: "long",
                          year: "numeric",
                        })}
                      </p>
                      <p className="mt-5 font-mono text-[11px] tracking-wider text-body">
                        {t("certificates.code")}: {certificate.code}
                      </p>
                    </article>
                    <div className="no-print mt-3 flex flex-wrap gap-2">
                      <button
                        type="button"
                        onClick={() => window.print()}
                        className="rounded-pill bg-tangerine px-4 py-2 text-[13px] font-semibold text-white transition hover:bg-tangerine-dark focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
                      >
                        {t("certificates.print")}
                      </button>
                      <Link
                        href={`/verificar/${certificate.code}`}
                        className="rounded-pill border border-line px-4 py-2 text-[13px] font-medium text-body transition hover:border-tangerine focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
                      >
                        {t("certificates.verify")}
                      </Link>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </>
      )}
    </div>
  );
}
