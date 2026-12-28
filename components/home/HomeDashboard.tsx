"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";

import {
  ArrowIcon,
  BoltIcon,
  CardsIcon,
  CheckIcon,
  EarIcon,
  FlameIcon,
  LockIcon,
  MicIcon,
  PenIcon,
  StarIcon,
  TrophyIcon,
} from "@/components/icons";
import ProgressBar from "@/components/ui/ProgressBar";
import type { DashboardMission } from "@/lib/api";
import type { TranslationKey } from "@/lib/i18n";
import { shareText } from "@/lib/share";

import { useI18n } from "../LocaleProvider";
import ProgramProgress from "../ProgramProgress";
import { useDashboard } from "../app/DashboardProvider";
import Stars from "../ui/Stars";

const TRAIL_INDENT = [0, 24, 40, 24, 0];

/** Próximo passo da trilha: abre o player completo da lição. */
function lessonHref(lessonId: string | null | undefined): string {
  return lessonId ? `/lesson/${lessonId}` : "/app";
}

const SKILL_CARDS = [
  { href: "/fala", title: "home.skillSpeaking", desc: "home.skillSpeakingDesc", Icon: MicIcon },
  {
    href: "/escuta",
    title: "home.skillListening",
    desc: "home.skillListeningDesc",
    Icon: EarIcon,
  },
  {
    href: "/escrita",
    title: "home.skillWriting",
    desc: "home.skillWritingDesc",
    Icon: PenIcon,
  },
  { href: "/cartas", title: "home.skillCards", desc: "home.skillCardsDesc", Icon: CardsIcon },
] as const;

const SKILL_LABELS: Record<string, TranslationKey> = {
  speaking: "home.skillSpeaking",
  listening: "home.skillListening",
  writing: "home.skillWriting",
  testing: "home.skillTesting",
};

const MISSION_LABELS: Record<string, TranslationKey> = {
  complete_lesson: "missions.complete_lesson",
  review_flashcards: "missions.review_flashcards",
  practice_speaking: "missions.practice_speaking",
  practice_listening: "missions.practice_listening",
  practice_writing: "missions.practice_writing",
  use_tutor: "missions.use_tutor",
  maintain_streak: "missions.maintain_streak",
  cards_streak: "missions.cards_streak",
  speaking_ok: "missions.speaking_ok",
  write_words: "missions.write_words",
};

function ScoreRing({ value, max }: { value: number; max: number }) {
  const radius = 34;
  const circumference = 2 * Math.PI * radius;
  const ratio = max > 0 ? Math.min(1, value / max) : 0;
  return (
    <svg width="88" height="88" viewBox="0 0 88 88" aria-hidden="true" className="-rotate-90">
      <circle
        cx="44"
        cy="44"
        r={radius}
        className="stroke-tangerine-tint"
        strokeWidth="9"
        fill="none"
      />
      <circle
        cx="44"
        cy="44"
        r={radius}
        className="stroke-tangerine"
        strokeWidth="9"
        fill="none"
        strokeLinecap="round"
        strokeDasharray={circumference}
        strokeDashoffset={circumference * (1 - ratio)}
      />
    </svg>
  );
}

function missionLabel(mission: DashboardMission, t: ReturnType<typeof useI18n>["t"]) {
  const key = MISSION_LABELS[mission.type];
  if (!key) return mission.type;
  return t(key, { target: mission.target });
}

export default function HomeDashboard() {
  const { t, locale } = useI18n();
  const { dashboard, loading, failed, reload } = useDashboard();
  const [sharedBadge, setSharedBadge] = useState<string | null>(null);
  const [generating, setGenerating] = useState(false);
  const [greeting, setGreeting] = useState<TranslationKey>("home.morning");
  const [renewHours, setRenewHours] = useState<number | null>(null);

  useEffect(() => {
    const hour = new Date().getHours();
    setGreeting(hour < 12 ? "home.morning" : hour < 18 ? "home.afternoon" : "home.evening");
    const now = new Date();
    const midnight = new Date(now);
    midnight.setHours(24, 0, 0, 0);
    setRenewHours(Math.max(0, Math.ceil((midnight.getTime() - now.getTime()) / 3_600_000)));
  }, []);

  const week = dashboard?.xp.week ?? [];
  const weekTotal = dashboard?.xp.week_total ?? 0;
  const maxXp = Math.max(...week.map((day) => day.xp), 1);

  const weekLabels = useMemo(
    () =>
      week.map((day) => {
        const date = new Date(`${day.day}T12:00:00`);
        return new Intl.DateTimeFormat(locale, { weekday: "narrow" })
          .format(date)
          .toUpperCase();
      }),
    [week, locale],
  );

  const streak = dashboard?.streak.current ?? 0;
  const xpToday = dashboard?.xp.today ?? 0;
  const xpGoal = dashboard?.xp.goal ?? 50;
  const remaining = Math.max(0, xpGoal - xpToday);
  const goalDone = xpGoal > 0 && xpToday >= xpGoal;
  const league = dashboard?.league;
  const tierName = league ? t(`league.${league.tier}` as TranslationKey) : t("league.bronze");

  if (failed) {
    return (
      <section className="card p-8 text-center">
        <p className="text-sm text-body">{t("home.error")}</p>
        <button
          type="button"
          onClick={reload}
          className="mt-4 rounded-pill bg-tangerine px-5 py-2 text-sm font-semibold text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
        >
          {t("home.retry")}
        </button>
      </section>
    );
  }

  return (
    <div className="space-y-6">
      {/* ── Hero ──────────────────────────────────────────────────────── */}
      <section className="relative overflow-hidden rounded-[32px] bg-gradient-to-br from-tangerine-light via-tangerine to-tangerine-dark p-6 text-white sm:p-8">
        <div className="dot-grid absolute -right-10 -top-10 h-64 w-64 opacity-40 [mask-image:radial-gradient(circle,black,transparent_70%)]" />
        <div className="relative grid items-center gap-6 sm:grid-cols-[1fr_auto]">
          <div className="min-w-0">
            <p className="mb-2 text-[12px] font-semibold uppercase tracking-[0.12em]">
              {t(greeting)}
              {dashboard?.user_name ? `, ${dashboard.user_name}` : ""}
            </p>
            <h1 className="text-[30px] font-bold leading-[1.08] tracking-tight sm:text-[40px]">
              {loading
                ? "…"
                : goalDone
                  ? t("home.goalDone")
                  : t("home.goalRemaining", { xp: remaining })}
            </h1>
            <p className="mt-3 max-w-md text-[16px] leading-relaxed">
              {goalDone ? t("home.goalDoneSubtitle") : t("home.goalSubtitle")}
            </p>
            {dashboard?.next_lesson.lesson_id ? (
              <Link
                href={lessonHref(dashboard.next_lesson.lesson_id)}
                className="mt-6 inline-flex items-center gap-4 rounded-pill bg-white py-2 pl-6 pr-2 text-[15px] font-semibold text-tangerine-darker shadow-lift transition-transform hover:scale-[1.04] active:scale-[0.96]"
              >
                {t("home.continueLesson")}
                <span className="flex h-9 w-9 items-center justify-center rounded-full bg-tangerine text-white">
                  <ArrowIcon size={18} />
                </span>
              </Link>
            ) : (
              <span className="mt-6 inline-flex items-center gap-4 rounded-pill bg-white/70 py-2 pl-6 pr-2 text-[15px] font-semibold text-tangerine-darker">
                {t("home.programPreparing")}
                <span className="flex h-9 w-9 items-center justify-center rounded-full bg-tangerine-tint text-tangerine-dark">
                  <ArrowIcon size={18} />
                </span>
              </span>
            )}
          </div>
          {/* Mesmo mascote da landing (imagem original), não o SVG do redesign. */}
          <img
            src="/mascot.webp"
            alt=""
            width={612}
            height={616}
            decoding="async"
            draggable={false}
            className="hidden h-[140px] w-auto drop-shadow-[0_24px_30px_oklch(0.45_0.15_35/0.35)] sm:block"
          />
        </div>
      </section>

      {/* ── Geração em andamento: um cartão por idioma estudado ──────────── */}
      <ProgramProgress className="" onPendingChange={setGenerating} onFinished={reload} />

      {/* ── Stats ─────────────────────────────────────────────────────── */}
      <section className="grid gap-4 sm:grid-cols-3">
        <div className="card flex items-center gap-4 p-6">
          <span className="flex h-14 w-14 shrink-0 items-center justify-center rounded-2xl bg-tangerine-soft text-tangerine">
            <FlameIcon size={28} />
          </span>
          <div>
            <p className="text-[38px] font-bold leading-none text-tangerine-darker">{streak}</p>
            <p className="mt-1 text-[13px] text-body">
              {streak === 1 ? t("home.streakDay") : t("home.streakDays", { count: streak })}
            </p>
          </div>
        </div>

        <div className="card flex items-center gap-4 p-6">
          <div className="relative shrink-0">
            <ScoreRing value={xpToday} max={xpGoal} />
            <span className="absolute inset-0 flex items-center justify-center text-[15px] font-bold">
              {xpToday}/{xpGoal}
            </span>
          </div>
          <div>
            <p className="text-[18px] font-semibold">{t("home.dailyGoal")}</p>
            <p className="mt-1 text-[13px] text-body">{t("home.xpToday")}</p>
          </div>
        </div>

        <div className="card p-6">
          <div className="mb-3 flex items-center justify-between">
            <p className="text-[14px] font-semibold">{t("home.weekXp")}</p>
            <span className="flex items-center gap-1 text-[14px] font-bold text-tangerine-darker">
              <BoltIcon size={16} />
              {new Intl.NumberFormat(locale).format(weekTotal)}
            </span>
          </div>
          <div className="flex h-16 items-end gap-2">
            {week.map((day, index) => (
              <div key={day.day} className="flex flex-1 flex-col items-center gap-1">
                <div
                  className={`w-full rounded-md ${
                    index === week.length - 1 ? "bg-tangerine" : "bg-tangerine-tint"
                  }`}
                  style={{ height: `${Math.max(6, (day.xp / maxXp) * 48)}px` }}
                />
                <span className="text-[11px] text-body-light">{weekLabels[index]}</span>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* ── Trilha + missões/liga ─────────────────────────────────────── */}
      <section className="grid items-start gap-6 lg:grid-cols-12">
        <div className="card p-6 lg:col-span-7">
          {dashboard?.unit ? (
            <>
              <p className="eyebrow mb-2">
                {t("home.unitLabel", {
                  number: dashboard.unit.number,
                  level: dashboard.unit.level,
                })}
              </p>
              <h2 className="mb-6 text-[20px] font-semibold">{dashboard.unit.title}</h2>
              <ol className="relative space-y-3">
                {dashboard.lessons.map((lesson, index) => {
                  const state = lesson.status;
                  const icon =
                    state === "completed" ? (
                      <CheckIcon size={22} />
                    ) : state === "current" ? (
                      <StarIcon size={22} />
                    ) : (
                      <LockIcon size={20} />
                    );
                  const subtitle =
                    state === "completed"
                      ? t("home.lessonDone")
                      : state === "current"
                        ? t("home.lessonCurrent", {
                            done: lesson.exercise_done,
                            total: lesson.exercise_total,
                          })
                        : t("home.lessonLocked");
                  const body = (
                    <>
                      <span
                        className={`flex h-12 w-12 shrink-0 items-center justify-center rounded-full ${
                          state === "completed"
                            ? "bg-tangerine text-white"
                            : state === "current"
                              ? "bg-white text-tangerine ring-[3px] ring-tangerine"
                              : "bg-mist text-body-light"
                        }`}
                      >
                        {icon}
                      </span>
                      <div className="min-w-0">
                        <p
                          className={`truncate text-[15px] font-semibold ${
                            state === "locked" ? "text-body-light" : "text-ink"
                          }`}
                        >
                          {lesson.title}
                        </p>
                        <p className="text-[12px] text-body-light">{subtitle}</p>
                        {(lesson.skills?.length ?? 0) > 0 ? (
                          <div className="mt-1.5 flex flex-wrap gap-1">
                            {(lesson.skills ?? []).map((entry) => (
                              <span
                                key={entry.skill}
                                className={`rounded-pill px-2 py-0.5 text-[10px] font-semibold ${
                                  state === "locked"
                                    ? "bg-mist text-body-light"
                                    : entry.done >= entry.total
                                      ? "bg-tangerine text-white"
                                      : "bg-tangerine-soft text-tangerine-darker"
                                }`}
                              >
                                {t(SKILL_LABELS[entry.skill] ?? "home.skillSpeaking")}{" "}
                                {entry.done}/{entry.total}
                              </span>
                            ))}
                          </div>
                        ) : null}
                        {state === "completed" ? (
                          <span className="mt-1 block">
                            <Stars value={lesson.stars ?? 0} />
                          </span>
                        ) : null}
                      </div>
                    </>
                  );
                  return (
                    <li
                      key={lesson.id}
                      className={`flex items-center gap-4 rounded-2xl p-3 ${
                        state === "current" ? "bg-tangerine-soft" : ""
                      }`}
                      style={{ marginLeft: `${TRAIL_INDENT[index] ?? 0}px` }}
                    >
                      {state === "current" ? (
                        <Link
                          href={lessonHref(lesson.id)}
                          className="flex w-full items-center gap-4 rounded-2xl focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
                        >
                          {body}
                        </Link>
                      ) : (
                        body
                      )}
                    </li>
                  );
                })}
              </ol>
            </>
          ) : (
            <p className="py-8 text-center text-sm text-body">
              {generating ? t("home.generatingProgram") : t("home.noUnits")}
            </p>
          )}
        </div>

        <div className="space-y-6 lg:col-span-5">
          <div className="card p-6">
            <div className="mb-4 flex items-center justify-between">
              <h2 className="text-[18px] font-semibold">{t("home.missions")}</h2>
              {renewHours !== null ? (
                <span className="text-[12px] text-body-light">
                  {t("home.missionRenew", { hours: renewHours })}
                </span>
              ) : null}
            </div>
            <ul className="space-y-4">
              {dashboard?.missions.map((mission) => (
                <li key={mission.id}>
                  <div className="mb-2 flex items-center justify-between gap-3 text-[14px]">
                    <span className={mission.completed ? "text-body-light line-through" : "text-ink"}>
                      {missionLabel(mission, t)}
                    </span>
                    <span className="shrink-0 font-semibold text-tangerine-darker">
                      +{mission.xp_reward} XP
                    </span>
                  </div>
                  <ProgressBar
                    value={mission.target > 0 ? mission.progress / mission.target : 0}
                    label={missionLabel(mission, t)}
                  />
                </li>
              ))}
            </ul>
          </div>

          <div className="card p-6">
            <div className="mb-4 flex items-center gap-2">
              <TrophyIcon size={20} className="text-tangerine" />
              <h2 className="text-[18px] font-semibold">{t("home.league", { tier: tierName })}</h2>
              {league ? (
                <p className="text-[12px] text-body-light">
                  {t("home.leagueSeason", {
                    season: league.season,
                    week: league.season_week,
                  })}{" "}
                  · {t("home.leagueReward")}
                </p>
              ) : null}
            </div>
            <ul className="space-y-1">
              {league?.entries.map((entry) => (
                <li
                  key={entry.user_id}
                  className={`flex items-center gap-3 rounded-xl px-3 py-2 text-[14px] ${
                    entry.me ? "bg-tangerine-soft font-semibold" : ""
                  }`}
                >
                  <span
                    className={`w-5 text-center font-bold ${
                      entry.rank === 1 ? "text-tangerine-darker" : "text-body-light"
                    }`}
                  >
                    {entry.rank}
                  </span>
                  <span className="flex-1 truncate">
                    {entry.me ? t("home.leagueYou") : entry.name}
                  </span>
                  <span className="text-body">
                    {new Intl.NumberFormat(locale).format(entry.xp)} XP
                  </span>
                </li>
              ))}
            </ul>
            {league && league.entries.length < 2 ? (
              <p className="mt-3 text-[12px] text-body-light">{t("home.leagueEmpty")}</p>
            ) : null}
            <p className="mt-3 text-[12px] text-body-light">
              {t("home.leaguePromotion", { count: league?.promotion_slots ?? 3 })}
            </p>
          </div>
        </div>
      </section>

      {/* ── Selos ─────────────────────────────────────────────────────── */}
      <section className="card p-6">
        <h2 className="mb-4 text-[18px] font-semibold">{t("home.badges")}</h2>
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
          {dashboard?.badges.map((badge) => {
            const label = t(`badges.${badge.slug}` as TranslationKey);
            return (
              <div
                key={badge.slug}
                className="flex flex-col items-center gap-2 text-center"
              >
                <span
                  className={`flex h-16 w-16 items-center justify-center rounded-full ${
                    badge.earned
                      ? "bg-gradient-to-br from-tangerine-light to-tangerine-dark text-white shadow-cta"
                      : "bg-mist text-body-light"
                  }`}
                >
                  {badge.earned ? <CheckIcon size={28} /> : <LockIcon size={24} />}
                </span>
                <span
                  className={`text-[13px] font-medium ${
                    badge.earned ? "text-ink" : "text-body-light"
                  }`}
                >
                  {label.startsWith("badges.") ? badge.slug : label}
                </span>
                {badge.earned ? (
                  <button
                    type="button"
                    onClick={() => {
                      const name = label.startsWith("badges.") ? badge.slug : label;
                      void shareText(
                        t("home.shareBadgeTitle"),
                        t("home.shareBadgeText", { badge: name }),
                        `${window.location.origin}/`,
                      ).then((result) => {
                        if (result === "failed") return;
                        setSharedBadge(badge.slug);
                        window.setTimeout(() => setSharedBadge(null), 2000);
                      });
                    }}
                    className="text-[11px] font-medium text-tangerine-dark underline decoration-tangerine-tint underline-offset-2 hover:text-tangerine focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
                  >
                    {sharedBadge === badge.slug
                      ? t("home.shared")
                      : t("home.share")}
                  </button>
                ) : null}
              </div>
            );
          })}
        </div>
      </section>

      {/* ── Atalhos ───────────────────────────────────────────────────── */}
      <section>
        <p className="eyebrow mb-3">{t("home.practiceNow")}</p>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {SKILL_CARDS.map(({ href, title, desc, Icon }) => (
            <Link
              key={href}
              href={href}
              className="card group p-6 transition-all duration-500 hover:-translate-y-1 hover:shadow-lift"
            >
              <span className="mb-4 flex h-12 w-12 items-center justify-center rounded-2xl bg-tangerine-soft text-tangerine">
                <Icon size={24} />
              </span>
              <h3 className="mb-1 text-[18px] font-semibold">{t(title)}</h3>
              <p className="text-[14px] leading-relaxed text-body">{t(desc)}</p>
            </Link>
          ))}
        </div>
      </section>
    </div>
  );
}
