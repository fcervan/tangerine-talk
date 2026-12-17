"use client";

import Link from "next/link";

import { useI18n } from "@/components/LocaleProvider";
import Stars from "@/components/ui/Stars";
import type { ReviewLesson } from "@/lib/api";

export type SummaryTier = "excellent" | "great" | "good" | "almost" | "keepGoing";

/** Faixa de elogio pelo percentual de acerto da rodada. */
export function summaryTier(correct: number, total: number): SummaryTier {
  const percent = total > 0 ? Math.round((correct / total) * 100) : 0;
  if (total > 0 && correct >= total) return "excellent";
  if (percent >= 80) return "great";
  if (percent >= 60) return "good";
  if (percent >= 40) return "almost";
  return "keepGoing";
}

interface Props {
  correct: number;
  total: number;
  /** XP de bônus desta conclusão; `null`/0 quando não houve pagamento. */
  xp?: number | null;
  /** Lição já estava concluída antes desta rodada (sem XP novo). */
  alreadyCompleted?: boolean;
  lessonTitle?: string | null;
  unitTitle?: string | null;
  reviewLessons?: ReviewLesson[];
  onReplay?: (lessonId: string) => void;
  backHref?: string;
  backLabel?: string;
}

const RING = 2 * Math.PI * 52;

/**
 * Tela de finalização de uma sequência de exercícios: placar da rodada,
 * faixa de elogio e próximos passos.
 */
export default function ExerciseSummary({
  correct,
  total,
  xp,
  alreadyCompleted,
  lessonTitle,
  unitTitle,
  reviewLessons = [],
  onReplay,
  backHref = "/curriculum",
  backLabel,
}: Props) {
  const { t } = useI18n();
  const tier = summaryTier(correct, total);
  const percent = total > 0 ? Math.round((correct / total) * 100) : 0;
  const offset = RING - (RING * Math.max(0, Math.min(100, percent))) / 100;
  const showXp = typeof xp === "number" && xp > 0;

  return (
    <section className="card mx-auto max-w-2xl p-8 text-center sm:p-10">
      <div className="relative mx-auto h-32 w-32">
        <svg viewBox="0 0 120 120" className="h-full w-full -rotate-90" aria-hidden="true">
          <circle cx="60" cy="60" r="52" fill="none" stroke="#FFE9DC" strokeWidth="10" />
          <circle
            cx="60"
            cy="60"
            r="52"
            fill="none"
            stroke="#FF5A0A"
            strokeWidth="10"
            strokeLinecap="round"
            strokeDasharray={RING}
            strokeDashoffset={offset}
            className="transition-[stroke-dashoffset] duration-700"
          />
        </svg>
        <div className="absolute inset-0 flex flex-col items-center justify-center">
          <span className="text-[30px] font-bold leading-none text-tangerine-darker">
            {percent}%
          </span>
          <span className="mt-1 text-[12px] font-medium text-body-light">
            {correct}/{total}
          </span>
        </div>
      </div>

      <p className="mt-5 text-[13px] font-semibold uppercase tracking-[0.12em] text-body-light">
        {t("practice.summary.correctOf", { correct, total })}
      </p>
      <h2 className="mt-2 text-[26px] font-bold leading-tight tracking-tight text-ink sm:text-[32px]">
        {t(`practice.summary.${tier}.title` as const)}
      </h2>
      <p className="mx-auto mt-3 max-w-md text-[15px] leading-relaxed text-body">
        {t(`practice.summary.${tier}.body` as const)}
      </p>

      {showXp ? (
        <p className="mt-4 inline-flex items-center gap-2 rounded-pill bg-tangerine-soft px-4 py-1.5 text-[14px] font-semibold text-tangerine-darker">
          {t("practice.summary.xpBonus", { xp })}
        </p>
      ) : null}
      {alreadyCompleted ? (
        <p className="mx-auto mt-4 max-w-md rounded-2xl bg-mist px-4 py-3 text-[13px] leading-relaxed text-body">
          {t("practice.summary.alreadyCompleted")}
        </p>
      ) : null}

      {lessonTitle ? (
        <p className="mt-4 text-[13px] font-medium text-tangerine-darker">
          {lessonTitle}
          {unitTitle ? ` · ${unitTitle}` : ""}
        </p>
      ) : null}

      {reviewLessons.length > 0 && onReplay ? (
        <div className="mt-7 text-left">
          <p className="eyebrow mb-3">{t("practice.summary.reviewTitle")}</p>
          <ul className="space-y-2">
            {reviewLessons.map((lesson) => (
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
                  onClick={() => onReplay(lesson.id)}
                  className="rounded-pill bg-white px-3 py-1.5 text-[12px] font-semibold text-tangerine-darker ring-1 ring-tangerine-tint transition hover:bg-tangerine-soft focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
                >
                  {t("practice.summary.review")}
                </button>
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      <div className="mt-8 flex flex-wrap justify-center gap-3">
        <Link
          href={backHref}
          className="inline-flex items-center gap-2 rounded-pill bg-tangerine-dark px-6 py-3 text-[15px] font-semibold text-white shadow-cta transition hover:bg-tangerine focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
        >
          {backLabel ?? t("practice.summary.backToTrail")}
        </Link>
        <Link
          href="/app"
          className="inline-flex items-center gap-2 rounded-pill bg-tangerine-soft px-5 py-3 text-[15px] font-semibold text-tangerine-darker transition hover:bg-tangerine-tint focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
        >
          {t("practice.summary.home")}
        </Link>
      </div>
    </section>
  );
}
