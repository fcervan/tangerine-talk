"use client";

import Link from "next/link";

import ProgressBar from "@/components/ui/ProgressBar";
import RichText from "@/components/ui/RichText";
import Stars from "@/components/ui/Stars";
import { useI18n } from "@/components/LocaleProvider";
import type { SkillSession } from "@/lib/api";

export default function PracticeHeader({
  eyebrow,
  title,
  subtitle,
  value,
  progressLabel,
  session,
  onReplay,
}: {
  eyebrow: string;
  title: string;
  subtitle: string;
  /** 0–1 */
  value: number;
  progressLabel: string;
  /** Contexto da trilha: unidade, posição da lição, estrelas e próximo nó. */
  session?: SkillSession | null;
  /** Reabre uma lição concluída para revisão (sem XP). */
  onReplay?: (lessonId: string) => void;
}) {
  const { t } = useI18n();
  const lessonNumber = session?.lesson_number ?? 0;
  const lessonCount = session?.lesson_count ?? 0;
  const lessonDone = session?.lesson_done ?? 0;
  const lessonTotal = session?.lesson_total ?? 0;
  return (
    <div className="mb-6">
      <ProgressBar value={value} label={progressLabel} />
      {session ? (
        <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-2 rounded-2xl bg-mist px-4 py-2.5 text-[12px] text-body">
          <span className="font-semibold text-ink">{session.lesson.title}</span>
          <span>{session.unit.title}</span>
          {lessonCount > 0 ? (
            <span>
              {t("practice.trail.lesson", { number: lessonNumber, count: lessonCount })}
            </span>
          ) : null}
          <Stars value={session.lesson.stars ?? 0} label={t("practice.trail.stars")} />
          {lessonTotal > 0 ? (
            <span className="rounded-pill bg-white px-2 py-0.5 font-medium text-body ring-1 ring-line">
              {t("practice.trail.lessonProgress", { done: lessonDone, total: lessonTotal })}
            </span>
          ) : null}
          {session.replay ? (
            <span className="rounded-pill bg-tangerine-soft px-2 py-0.5 font-semibold text-tangerine-darker">
              {t("practice.trail.replay")}
            </span>
          ) : null}
          {session.next_unit_title ? (
            <span className="ml-auto inline-flex items-center gap-1.5 text-body-light">
              <span aria-hidden>🔒</span>
              {t("practice.trail.next", { title: session.next_unit_title })}
            </span>
          ) : null}
        </div>
      ) : null}
      {session ? (
        <div className="mt-2 flex flex-wrap items-center gap-2 text-[12px]">
          <Link
            href="/sua-trilha"
            className="rounded-pill bg-white px-2.5 py-1 font-medium text-body ring-1 ring-line transition hover:text-tangerine-darker hover:ring-tangerine-tint focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
          >
            {t("practice.trail.backToTrail")}
          </Link>
          <Link
            href={`/lesson/${session.lesson.id}`}
            className="rounded-pill bg-white px-2.5 py-1 font-medium text-tangerine-darker ring-1 ring-tangerine-tint transition hover:bg-tangerine-soft focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
          >
            {t("practice.trail.openLesson")}
          </Link>
        </div>
      ) : null}
      {session && !session.replay && onReplay && (session.review_lessons?.length ?? 0) > 0 ? (
        <div className="mt-2 flex flex-wrap items-center gap-2 text-[12px] text-body">
          <span>{t("practice.trail.reviewLabel")}</span>
          {(session.review_lessons ?? []).slice(0, 3).map((lesson) => (
            <button
              key={lesson.id}
              type="button"
              onClick={() => onReplay(lesson.id)}
              className="inline-flex items-center gap-1.5 rounded-pill bg-white px-2.5 py-1 font-medium text-tangerine-darker ring-1 ring-tangerine-tint transition hover:bg-tangerine-soft focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
            >
              {lesson.title}
              <Stars value={lesson.stars} size={11} />
            </button>
          ))}
        </div>
      ) : null}
      <div className="mt-6">
        <p className="eyebrow mb-2">{eyebrow}</p>
        <h1 className="text-[28px] font-bold leading-[1.12] tracking-tight sm:text-[36px]">
          <RichText text={title} />
        </h1>
        <p className="mt-3 max-w-xl text-[15px] leading-relaxed text-body">{subtitle}</p>
      </div>
    </div>
  );
}
