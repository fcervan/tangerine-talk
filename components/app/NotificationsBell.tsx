"use client";

import { useCallback, useEffect, useState } from "react";

import { useI18n } from "@/components/LocaleProvider";
import {
  apiFetch,
  type AppNotification,
  type NotificationList,
} from "@/lib/api";

import { useDashboard } from "./DashboardProvider";

const REMINDER_KEY = "tt_practice_reminder";
const REMINDER_HOUR = 19;

/**
 * Inbox de notificações + lembrete diário.
 *
 * O lembrete usa a Notification API do navegador enquanto o app está aberto
 * (não há serviço de push configurado). Uma vez por dia, depois das 19h, se a
 * meta de XP do dia não foi batida.
 */
export default function NotificationsBell() {
  const { t } = useI18n();
  const { dashboard } = useDashboard();
  const [data, setData] = useState<NotificationList | null>(null);
  const [open, setOpen] = useState(false);
  const [reminder, setReminder] = useState(false);

  const load = useCallback(async () => {
    try {
      setData(await apiFetch<NotificationList>("/me/notifications"));
    } catch {
      setData({ unread: 0, items: [] });
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    setReminder(window.localStorage.getItem(REMINDER_KEY) === "1");
  }, []);

  const goalDone = dashboard ? dashboard.xp.today >= dashboard.xp.goal : true;

  useEffect(() => {
    if (!reminder || goalDone || typeof window === "undefined" || !("Notification" in window)) {
      return;
    }
    const tick = () => {
      const now = new Date();
      if (now.getHours() < REMINDER_HOUR) return;
      const today = now.toISOString().slice(0, 10);
      if (window.localStorage.getItem(`${REMINDER_KEY}_shown`) === today) return;
      window.localStorage.setItem(`${REMINDER_KEY}_shown`, today);
      new Notification(t("notifications.reminderTitle"), {
        body: t("notifications.reminderBody"),
        tag: "tt-practice",
      });
    };
    tick();
    const timer = window.setInterval(tick, 60_000);
    return () => window.clearInterval(timer);
  }, [reminder, goalDone, t]);

  async function toggleReminder() {
    const next = !reminder;
    if (next && "Notification" in window && Notification.permission === "default") {
      await Notification.requestPermission();
    }
    setReminder(next);
    window.localStorage.setItem(REMINDER_KEY, next ? "1" : "0");
  }

  async function markRead(notification: AppNotification) {
    if (notification.read) return;
    await apiFetch(`/me/notifications/${notification.id}/read`, { method: "POST" });
    await load();
  }

  async function markAll() {
    await apiFetch("/me/notifications/read-all", { method: "POST" });
    await load();
  }

  function label(item: AppNotification): string {
    if (item.kind === "league_week") {
      return t("notifications.leagueWeek", {
        rank: String(item.data.rank ?? "–"),
        reward: String(item.data.reward ?? 0),
      });
    }
    return t("notifications.generic");
  }

  const unread = data?.unread ?? 0;

  return (
    <details
      className="group relative"
      onToggle={(event) => setOpen((event.currentTarget as HTMLDetailsElement).open)}
    >
      <summary
        className="relative flex cursor-pointer list-none items-center justify-center rounded-full p-2 text-body transition hover:bg-mist [&::-webkit-details-marker]:hidden focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
        aria-label={t("notifications.bell")}
      >
        <span aria-hidden className="text-[18px]">🔔</span>
        {unread > 0 ? (
          <span className="absolute -right-0.5 -top-0.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-tangerine px-1 text-[10px] font-bold text-white">
            {unread > 9 ? "9+" : unread}
          </span>
        ) : null}
      </summary>

      {open ? (
        <div className="absolute bottom-full right-0 z-40 mb-2 w-80 rounded-2xl border border-line bg-white p-3 shadow-lift">
          <div className="flex items-center justify-between px-1">
            <p className="text-[13px] font-semibold text-ink">{t("notifications.title")}</p>
            {unread > 0 ? (
              <button
                type="button"
                onClick={() => void markAll()}
                className="text-[11px] font-medium text-tangerine-dark underline"
              >
                {t("notifications.markAll")}
              </button>
            ) : null}
          </div>

          <ul className="mt-2 max-h-64 space-y-1 overflow-y-auto">
            {(data?.items ?? []).length === 0 ? (
              <li className="px-2 py-4 text-center text-[12px] text-body">
                {t("notifications.empty")}
              </li>
            ) : (
              (data?.items ?? []).map((item) => (
                <li key={item.id}>
                  <button
                    type="button"
                    onClick={() => void markRead(item)}
                    className={`w-full rounded-xl px-3 py-2 text-left text-[12px] leading-snug transition hover:bg-mist ${
                      item.read ? "text-body" : "font-medium text-ink"
                    }`}
                  >
                    {!item.read ? (
                      <span className="mr-1.5 inline-block h-1.5 w-1.5 rounded-full bg-tangerine align-middle" />
                    ) : null}
                    {label(item)}
                  </button>
                </li>
              ))
            )}
          </ul>

          <label className="mt-2 flex items-center justify-between gap-2 rounded-xl bg-mist px-3 py-2 text-[12px] text-body">
            <span>{t("notifications.reminder")}</span>
            <input
              type="checkbox"
              checked={reminder}
              onChange={() => void toggleReminder()}
              className="h-4 w-4 accent-tangerine"
            />
          </label>
        </div>
      ) : null}
    </details>
  );
}
