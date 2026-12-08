"use client";

import Link from "next/link";

import { useI18n } from "@/components/LocaleProvider";

export default function PracticeState({
  status,
  onRetry,
}: {
  status: "loading" | "empty" | "completed" | "error";
  onRetry: () => void;
}) {
  const { t } = useI18n();

  if (status === "loading") {
    return (
      <div className="card flex min-h-[320px] items-center justify-center p-8">
        <div className="flex items-center gap-3 text-sm text-body">
          <span className="h-5 w-5 animate-spin rounded-full border-2 border-tangerine-tint border-t-tangerine" />
          {t("practice.loading")}
        </div>
      </div>
    );
  }

  if (status === "completed") {
    return (
      <div className="card p-8 text-center">
        <p className="text-[20px] font-semibold text-ink">{t("practice.completed.title")}</p>
        <p className="mt-2 text-sm text-body">{t("practice.completed.body")}</p>
        <Link
          href="/app"
          className="mt-5 inline-flex items-center gap-2 rounded-pill bg-tangerine-dark px-5 py-2.5 text-sm font-semibold text-white shadow-cta focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
        >
          {t("practice.completed.back")}
        </Link>
      </div>
    );
  }

  return (
    <div className="card p-8 text-center">
      <p className="text-sm text-body">
        {status === "empty" ? t("practice.empty") : t("practice.error")}
      </p>
      <button
        type="button"
        onClick={onRetry}
        className="mt-5 inline-flex items-center gap-2 rounded-pill bg-tangerine-soft px-5 py-2.5 text-sm font-semibold text-tangerine-darker transition hover:bg-tangerine-tint focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
      >
        {t("practice.retry")}
      </button>
    </div>
  );
}
