"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { useI18n } from "@/components/LocaleProvider";
import { apiFetch, type CertificateVerification } from "@/lib/api";
import { languageName } from "@/lib/i18n";

/** Verificação pública de um certificado pelo código impresso. */
export default function VerifyCertificatePage({ params }: { params: { code: string } }) {
  const { t, locale } = useI18n();
  const [result, setResult] = useState<CertificateVerification | null>(null);

  useEffect(() => {
    let active = true;
    apiFetch<CertificateVerification>(
      `/certificates/verify/${encodeURIComponent(params.code)}`,
    )
      .then((data) => {
        if (active) setResult(data);
      })
      .catch(() => {
        if (active) setResult({ valid: false });
      });
    return () => {
      active = false;
    };
  }, [params.code]);

  return (
    <div className="mx-auto max-w-xl px-5 py-16">
      <p className="eyebrow mb-2">{t("certificates.verifyEyebrow")}</p>
      <h1 className="text-[28px] font-bold tracking-tight text-ink">
        {t("certificates.verifyTitle")}
      </h1>
      <p className="mt-2 font-mono text-[13px] text-body">{params.code}</p>

      {result === null ? (
        <p className="mt-8 text-sm text-body">{t("common.loading")}</p>
      ) : result.valid ? (
        <div className="card mt-8 p-8">
          <p className="text-[16px] font-semibold text-tangerine-darker">
            {t("certificates.verifyValid")}
          </p>
          <dl className="mt-4 space-y-2 text-[14px]">
            <div className="flex justify-between gap-4">
              <dt className="text-body">{t("certificates.holder")}</dt>
              <dd className="font-medium text-ink">{result.holder}</dd>
            </div>
            <div className="flex justify-between gap-4">
              <dt className="text-body">{t("certificates.language")}</dt>
              <dd className="font-medium text-ink">
                {languageName(locale, result.language ?? "")}
              </dd>
            </div>
            <div className="flex justify-between gap-4">
              <dt className="text-body">{t("certificates.level")}</dt>
              <dd className="font-medium text-ink">{result.level}</dd>
            </div>
            <div className="flex justify-between gap-4">
              <dt className="text-body">{t("certificates.issuedAt")}</dt>
              <dd className="font-medium text-ink">
                {result.issued_at
                  ? new Date(result.issued_at).toLocaleDateString(locale)
                  : "—"}
              </dd>
            </div>
          </dl>
        </div>
      ) : (
        <div className="card mt-8 p-8 text-center">
          <p className="text-[16px] font-semibold text-ink">
            {t("certificates.verifyInvalid")}
          </p>
          <p className="mt-2 text-sm text-body">{t("certificates.verifyInvalidBody")}</p>
        </div>
      )}

      <Link
        href="/"
        className="mt-8 inline-block text-[13px] font-medium text-tangerine-dark underline"
      >
        {t("certificates.backHome")}
      </Link>
    </div>
  );
}
