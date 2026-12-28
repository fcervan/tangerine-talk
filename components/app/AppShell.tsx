"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import type { ReactNode } from "react";

import { BoltIcon, CardsIcon, ChatIcon, FlameIcon, HomeIcon, RotateIcon, TreeIcon, UserIcon, ArrowIcon } from "@/components/icons";
import Logo from "@/components/Logo";
import NotificationsBell from "./NotificationsBell";
import { clearConsent } from "@/lib/analytics";
import { apiFetch, jsonBody } from "@/lib/api";
import { AVAILABLE_LOCALES, languageName, type TranslationKey } from "@/lib/i18n";

import { useI18n } from "../LocaleProvider";
import { useDashboard } from "./DashboardProvider";

const NAV = [
  { href: "/app", key: "nav.home", Icon: HomeIcon },
  { href: "/sua-trilha", key: "nav.curriculum", Icon: TreeIcon },
  { href: "/cartas", key: "nav.cards", Icon: CardsIcon },
  { href: "/entrevistas", key: "nav.interview", Icon: ChatIcon },
  { href: "/revisao", key: "nav.review", Icon: RotateIcon },
] as const;

function isActive(pathname: string, href: string): boolean {
  if (href === "/app") return pathname === "/app";
  // Uma lição aberta pertence à trilha: mantém o item ativo.
  if (href === "/sua-trilha" && pathname.startsWith("/lesson/")) return true;
  return pathname === href || pathname.startsWith(`${href}/`);
}

export default function AppShell({ children }: { children: ReactNode }) {
  const { t, locale, setLocale } = useI18n();
  const { dashboard, loading, reload } = useDashboard();
  const pathname = usePathname() ?? "";
  const router = useRouter();

  const streak = dashboard?.streak.current ?? 0;
  const xpToday = dashboard?.xp.today ?? 0;
  const xpGoal = dashboard?.xp.goal ?? 50;
  const remaining = Math.max(0, xpGoal - xpToday);
  const goalDone = xpGoal > 0 && xpToday >= xpGoal;

  async function logout() {
    try {
      await apiFetch("/auth/logout", { method: "POST" });
    } finally {
      router.push("/login");
    }
  }

  return (
    <div className="min-h-screen bg-mist font-sans text-ink">
      {/* ── Sidebar (desktop) ─────────────────────────────────────────── */}
      <aside className="fixed inset-y-0 left-0 z-20 hidden w-[248px] flex-col bg-white px-5 py-6 lg:flex">
        <Link href="/app" className="mb-10 flex items-center gap-2">
          <Logo size={40} />
        </Link>

        <nav className="flex flex-col gap-1" aria-label={t("nav.main")}>
          {NAV.map(({ href, key, Icon }) => {
            const active = isActive(pathname, href);
            return (
              <Link
                key={href}
                href={href}
                aria-current={active ? "page" : undefined}
                className={`flex items-center gap-3 rounded-2xl px-4 py-3 text-[15px] font-medium transition-colors hover:bg-tangerine-soft hover:text-ink ${
                  active
                    ? "bg-tangerine-soft font-semibold text-tangerine-darker"
                    : "text-body"
                }`}
              >
                <Icon size={20} />
                {t(key)}
              </Link>
            );
          })}
        </nav>

        <div className="mt-auto space-y-3">
          <div className="flex justify-end">
            <NotificationsBell />
          </div>
          <div className="rounded-[24px] bg-tangerine-tint p-5">
            <p className="eyebrow mb-2">{t("shell.dailyGoal")}</p>
            <p className="text-[14px] leading-relaxed text-body">
              {loading
                ? "…"
                : goalDone
                  ? t("shell.goalDone")
                  : t("shell.remaining", { xp: remaining })}
            </p>
          </div>

          <details className="group relative">
            <summary className="flex cursor-pointer list-none items-center gap-3 rounded-2xl px-3 py-2.5 text-[14px] font-medium text-body transition-colors hover:bg-mist [&::-webkit-details-marker]:hidden">
              <span className="flex h-9 w-9 items-center justify-center rounded-full bg-tangerine-soft text-tangerine-darker">
                <UserIcon size={18} />
              </span>
              <span className="min-w-0 flex-1 truncate">
                {dashboard?.user_name ?? t("nav.account")}
              </span>
              <span className="text-body-light transition-transform group-open:rotate-90">
                <ArrowIcon size={16} />
              </span>
            </summary>
            <div className="absolute bottom-full left-0 z-30 mb-2 w-full rounded-2xl border border-line bg-white p-2 shadow-lift">
              <Link
                href="/providers"
                className="block rounded-xl px-3 py-2 text-[14px] text-body hover:bg-mist hover:text-ink"
              >
                {t("nav.providers")}
              </Link>
              <Link
                href="/idiomas"
                className="block rounded-xl px-3 py-2 text-[14px] text-body hover:bg-mist hover:text-ink"
              >
                {t("nav.languages")}
              </Link>
              {dashboard && dashboard.study_languages.length > 1 ? (
                <label className="mt-1 block border-t border-line px-3 pt-3 text-[11px] font-semibold uppercase tracking-[0.12em] text-body-light">
                  {t("nav.activeLanguage")}
                  <select
                    value={dashboard.target_language ?? ""}
                    onChange={(event) => {
                      const next = event.target.value;
                      void apiFetch("/me", {
                        method: "PATCH",
                        body: jsonBody({ target_language: next }),
                      })
                        .then(() => reload())
                        .then(() => router.refresh());
                    }}
                    className="mt-1 w-full rounded-xl border border-line bg-white px-2 py-2 text-[14px] font-normal normal-case tracking-normal text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
                  >
                    {dashboard.study_languages.map((code) => (
                      <option key={code} value={code}>
                        {languageName(locale, code)}
                      </option>
                    ))}
                  </select>
                </label>
              ) : null}
              <Link
                href="/entrevistas"
                className="block rounded-xl px-3 py-2 text-[14px] text-body hover:bg-mist hover:text-ink"
              >
                {t("nav.interview")}
              </Link>
              <Link
                href="/roleplay"
                className="block rounded-xl px-3 py-2 text-[14px] text-body hover:bg-mist hover:text-ink"
              >
                {t("nav.roleplay")}
              </Link>
              <Link
                href="/certificado"
                className="block rounded-xl px-3 py-2 text-[14px] text-body hover:bg-mist hover:text-ink"
              >
                {t("nav.certificates")}
              </Link>
              <Link
                href="/revisao"
                className="block rounded-xl px-3 py-2 text-[14px] text-body hover:bg-mist hover:text-ink"
              >
                {t("nav.review")}
              </Link>
              <Link
                href="/progresso"
                className="block rounded-xl px-3 py-2 text-[14px] text-body hover:bg-mist hover:text-ink"
              >
                {t("nav.progress")}
              </Link>
              <Link
                href="/placement"
                className="block rounded-xl px-3 py-2 text-[14px] text-body hover:bg-mist hover:text-ink"
              >
                {t("nav.placement")}
              </Link>
              <Link
                href="/onboarding"
                className="block rounded-xl px-3 py-2 text-[14px] text-body hover:bg-mist hover:text-ink"
              >
                {t("nav.onboarding")}
              </Link>
              <label className="mt-1 block border-t border-line px-3 pt-3 text-[11px] font-semibold uppercase tracking-[0.12em] text-body-light">
                {t("nav.language")}
                <select
                  value={
                    (AVAILABLE_LOCALES as readonly string[]).includes(locale)
                      ? locale
                      : AVAILABLE_LOCALES[0]
                  }
                  onChange={(event) => void setLocale(event.target.value)}
                  className="mt-1 w-full rounded-xl border border-line bg-white px-2 py-2 text-[14px] font-normal normal-case tracking-normal text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
                >
                  {AVAILABLE_LOCALES.map((code) => (
                    <option key={code} value={code}>
                      {t(`locale.${code}` as TranslationKey)}
                    </option>
                  ))}
                </select>
              </label>
              <button
                type="button"
                onClick={clearConsent}
                className="mt-2 w-full rounded-xl px-3 py-2 text-left text-[14px] text-body hover:bg-mist hover:text-ink"
              >
                {t("nav.privacyPreferences")}
              </button>
              <button
                type="button"
                onClick={() => void logout()}
                className="mt-2 w-full rounded-xl px-3 py-2 text-left text-[14px] font-medium text-tangerine-darker hover:bg-tangerine-soft"
              >
                {t("nav.logout")}
              </button>
            </div>
          </details>
        </div>
      </aside>

      {/* ── Header (mobile) ───────────────────────────────────────────── */}
      <header className="sticky top-0 z-20 flex h-16 items-center justify-between bg-white px-5 shadow-[0_1px_0_#EDEDED] lg:hidden">
        <Link href="/app" className="flex items-center gap-2">
          <Logo size={34} />
        </Link>
        <div className="flex items-center gap-3 text-[14px] font-semibold">
          <NotificationsBell />
          <span className="flex items-center gap-1 text-tangerine-darker">
            <FlameIcon size={18} />
            {streak}
          </span>
          <span className="flex items-center gap-1 text-ink">
            <BoltIcon size={18} className="text-tangerine" />
            {xpToday}
          </span>
        </div>
      </header>

      {/* ── Conteúdo ──────────────────────────────────────────────────── */}
      <div className="app-content px-5 pb-28 pt-6 lg:ml-[248px] lg:px-10 lg:pb-12 lg:pt-10">
        <div className="mx-auto max-w-[1100px]">{children}</div>
      </div>

      {/* ── Bottom nav (mobile) ───────────────────────────────────────── */}
      <nav
        aria-label={t("nav.main")}
        className="fixed inset-x-0 bottom-0 z-20 grid grid-cols-5 bg-white px-2 pb-3 pt-2 shadow-[0_-1px_0_#EDEDED] lg:hidden"
      >
        {NAV.map(({ href, key, Icon }) => {
          const active = isActive(pathname, href);
          return (
            <Link
              key={href}
              href={href}
              aria-current={active ? "page" : undefined}
              className={`flex flex-col items-center gap-1 rounded-xl py-1.5 text-[11px] font-medium ${
                active ? "text-tangerine-darker" : "text-body-light"
              }`}
            >
              <Icon size={22} />
              {t(key)}
            </Link>
          );
        })}
      </nav>
    </div>
  );
}
