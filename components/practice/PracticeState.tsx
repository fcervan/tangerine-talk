"use client";

import Link from "next/link";

import Stars from "@/components/ui/Stars";
import { useI18n } from "@/components/LocaleProvider";
import type { SkillSession } from "@/lib/api";

export default function PracticeState({
  status,
  onRetry,
  session,
  onReplay,
}: {
  status: "loading" | "empty" | "completed" | "skillDone" | "skillMissing" | "error";
  onRetry: () => void;
  session?: SkillSession | null;
  onReplay?: (lessonId: string) => void;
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
    const reviews = session?.review_lessons ?? [];
    return (
      <div className="card p-8 text-center">
        <p className="text-[20px] font-semibold text-ink">{t("practice.completed.title")}</p>
        <p className="mt-2 text-sm text-body">{t("practice.completed.body")}</p>
        {reviews.length > 0 && onReplay ? (
          <div className="mt-6 text-left">
            <p className="eyebrow mb-3">{t("practice.completed.reviewTitle")}</p>
            <ul className="space-y-2">
              {reviews.map((lesson) => (
                <li
                  key={lesson.id}
                  className="flex items-center gap-3 rounded-2xl bg-mist px-4 py-3"
                >
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-[14px] font-semibold text-ink">
                      {lesson.title}
                    </p>
                    <p className="text-[12px] text-body-light">{lesson.unit_title}</p>
                  </div>
                  <Stars value={lesson.stars} />
                  <button
                    type="button"
                    onClick={() => void onReplay(lesson.id)}
                    className="rounded-pill bg-white px-3 py-1.5 text-[12px] font-semibold text-tangerine-darker ring-1 ring-tangerine-tint transition hover:bg-tangerine-soft focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
                  >
                    {t("practice.completed.review")}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        ) : null}
        <Link
          href="/app"
          className="mt-5 inline-flex items-center gap-2 rounded-pill bg-tangerine-dark px-5 py-2.5 text-sm font-semibold text-white shadow-cta focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
        >
          {t("practice.completed.back")}
        </Link>
      </div>
    );
  }

  if (status === "skillDone" || status === "skillMissing") {
    const lesson = session?.lesson;
    return (
      <div className="card p-8 text-center">
        <p className="text-[20px] font-semibold text-ink">
          {t(
            status === "skillDone"
              ? "practice.skillDone.title"
              : "practice.skillMissing.title",
          )}
        </p>
        <p className="mt-2 text-sm text-body">
          {t(
            status === "skillDone"
              ? "practice.skillDone.body"
              : "practice.skillMissing.body",
          )}
        </p>
        {lesson ? (
          <p className="mt-4 text-[13px] font-medium text-tangerine-darker">
            {lesson.title}
            {session?.unit ? ` · ${session.unit.title}` : ""}
          </p>
        ) : null}
        <div className="mt-5 flex flex-wrap justify-center gap-3">
          {lesson ? (
            <Link
              href={`/lesson/${lesson.id}`}
              className="inline-flex items-center gap-2 rounded-pill bg-tangerine-dark px-5 py-2.5 text-sm font-semibold text-white shadow-cta focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
            >
              {t("practice.trail.openLesson")}
            </Link>
          ) : null}
          <Link
            href="/sua-trilha"
            className="inline-flex items-center gap-2 rounded-pill bg-tangerine-soft px-5 py-2.5 text-sm font-semibold text-tangerine-darker transition hover:bg-tangerine-tint focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
          >
            {t("practice.trail.backToTrail")}
          </Link>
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
