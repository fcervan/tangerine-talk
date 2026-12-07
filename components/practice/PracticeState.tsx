"use client";

import { useI18n } from "@/components/LocaleProvider";

export default function PracticeState({
  status,
  onRetry,
}: {
  status: "loading" | "empty" | "error";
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
