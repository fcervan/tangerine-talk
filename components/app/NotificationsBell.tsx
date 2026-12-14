"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { useI18n } from "@/components/LocaleProvider";
import {
  apiFetch,
  jsonBody,
  type AppNotification,
  type NotificationList,
} from "@/lib/api";
import { pushSupported, subscribePush, unsubscribePush } from "@/lib/push";

import { useDashboard } from "./DashboardProvider";

const REMINDER_KEY = "tt_practice_reminder";
const REMINDER_HOUR = 19;

/**
 * Inbox de notificações + lembrete diário.
 *
 * Com Web Push (service worker + VAPID), o lembrete chega mesmo com o app
 * fechado: o backend guarda a inscrição e envia no horário local às 19h.
 * Em navegadores sem Push, cai no lembrete local — que só dispara com a aba
 * aberta e fica gravado no `localStorage`.
 */
export default function NotificationsBell() {
  const { t } = useI18n();
  const { dashboard } = useDashboard();
  const [data, setData] = useState<NotificationList | null>(null);
  const [open, setOpen] = useState(false);
  const [pos, setPos] = useState<{
    left: number;
    width: number;
    top?: number;
    bottom?: number;
    maxHeight: number;
  } | null>(null);
  const [reminder, setReminder] = useState(false);
  const [supported, setSupported] = useState(false);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const triggerRef = useRef<HTMLElement>(null);

  /**
   * O balão é `fixed` e limitado à viewport: na sidebar ele fica perto da
   * borda esquerda e um `absolute right-0` de 320px sairia da tela.
   */
  const place = useCallback(() => {
    const trigger = triggerRef.current;
    if (!trigger) return;
    const rect = trigger.getBoundingClientRect();
    const width = Math.min(320, window.innerWidth - 32);
    const left = Math.max(
      16,
      Math.min(rect.right - width, window.innerWidth - width - 16),
    );
    // Na sidebar (parte de baixo) abre para cima; no header mobile abre para
    // baixo. O `maxHeight` impede que o balão passe da viewport.
    const spaceAbove = rect.top - 24;
    const spaceBelow = window.innerHeight - rect.bottom - 24;
    if (spaceAbove > spaceBelow) {
      setPos({
        left,
        width,
        bottom: window.innerHeight - rect.top + 8,
        maxHeight: Math.max(160, spaceAbove),
      });
    } else {
      setPos({
        left,
        width,
        top: rect.bottom + 8,
        maxHeight: Math.max(160, spaceBelow),
      });
    }
  }, []);

  const load = useCallback(async () => {
    try {
      setData(await apiFetch<NotificationList>("/me/notifications"));
    } catch {
      setData({
        unread: 0,
        items: [],
        push: { subscribed: false, reminder_enabled: false },
      });
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    const isSupported = pushSupported();
    setSupported(isSupported);
    if (!isSupported) {
      setReminder(window.localStorage.getItem(REMINDER_KEY) === "1");
    }
  }, []);

  // O servidor é a fonte da verdade quando há Push.
  useEffect(() => {
    if (!supported || !data) return;
    setReminder(data.push.reminder_enabled);
  }, [supported, data]);

  // Mantém o balão colado ao sino ao rolar ou redimensionar.
  useEffect(() => {
    if (!open) return;
    window.addEventListener("resize", place);
    window.addEventListener("scroll", place, true);
    return () => {
      window.removeEventListener("resize", place);
      window.removeEventListener("scroll", place, true);
    };
  }, [open, place]);

  const goalDone = dashboard ? dashboard.xp.today >= dashboard.xp.goal : true;

  // Fallback local (sem Push): só funciona com a aba aberta.
  useEffect(() => {
    if (supported) return;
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
  }, [supported, reminder, goalDone, t]);

  async function toggleReminder() {
    if (busy) return;
    setNotice(null);
    setBusy(true);
    try {
      if (!supported) {
        const next = !reminder;
        setReminder(next);
        window.localStorage.setItem(REMINDER_KEY, next ? "1" : "0");
        return;
      }

      if (!reminder) {
        const payload = await subscribePush();
        if (!payload) {
          setNotice(t("notifications.pushBlocked"));
          return;
        }
        await apiFetch("/me/notifications/push/subscribe", {
          method: "POST",
          body: jsonBody({ ...payload, reminder_enabled: true }),
        });
        setReminder(true);
      } else {
        const endpoint = await unsubscribePush();
        if (endpoint) {
          await apiFetch("/me/notifications/push/unsubscribe", {
            method: "POST",
            body: jsonBody({ endpoint }),
          });
        }
        setReminder(false);
      }
      await load();
    } catch {
      setNotice(t("notifications.pushError"));
    } finally {
      setBusy(false);
    }
  }

  async function sendTest() {
    setNotice(null);
    try {
      await apiFetch("/me/notifications/push/test", { method: "POST" });
      setNotice(t("notifications.testSent"));
    } catch {
      setNotice(t("notifications.pushError"));
    }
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
      onToggle={(event) => {
        const isOpen = (event.currentTarget as HTMLDetailsElement).open;
        setOpen(isOpen);
        if (isOpen) place();
      }}
    >
      <summary
        ref={triggerRef}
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

      {open && pos ? (
        <div
          style={{
            position: "fixed",
            left: pos.left,
            top: pos.top,
            bottom: pos.bottom,
            width: pos.width,
            maxHeight: pos.maxHeight,
          }}
          className="z-50 overflow-y-auto rounded-2xl border border-line bg-white p-3 shadow-lift"
        >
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

          <div className="mt-2 rounded-xl bg-mist px-3 py-2">
            <label className="flex items-center justify-between gap-2 text-[12px] text-body">
              <span>{t("notifications.reminder")}</span>
              <input
                type="checkbox"
                checked={reminder}
                disabled={busy}
                onChange={() => void toggleReminder()}
                className="h-4 w-4 accent-tangerine"
              />
            </label>
            {supported ? (
              <p className="mt-1 text-[11px] leading-snug text-body">
                {t("notifications.pushHint")}
              </p>
            ) : null}
            {supported && reminder ? (
              <button
                type="button"
                onClick={() => void sendTest()}
                className="mt-1 text-[11px] font-medium text-tangerine-dark underline"
              >
                {t("notifications.sendTest")}
              </button>
            ) : null}
            {notice ? (
              <p className="mt-1 text-[11px] leading-snug text-body">{notice}</p>
            ) : null}
          </div>
        </div>
      ) : null}
    </details>
  );
}
