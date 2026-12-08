"use client";

import { useEffect, useRef, useState } from "react";

import { useI18n } from "@/components/LocaleProvider";
import {
  apiFetch,
  jsonBody,
  type RoleplayScenario,
  type TutorChatResult,
} from "@/lib/api";
import type { TranslationKey } from "@/lib/i18n";

interface Turn {
  role: "user" | "assistant";
  content: string;
}

/**
 * Cenários de conversação: a persona e as regras vivem no servidor; a tela
 * só escolhe o cenário, envia o histórico e mostra a resposta.
 */
export default function RoleplayPage() {
  const { t } = useI18n();
  const [scenarios, setScenarios] = useState<RoleplayScenario[]>([]);
  const [active, setActive] = useState<RoleplayScenario | null>(null);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let mounted = true;
    apiFetch<RoleplayScenario[]>("/roleplay/scenarios")
      .then((data) => {
        if (mounted) setScenarios(data);
      })
      .catch(() => {
        if (mounted) setFailed(true);
      });
    return () => {
      mounted = false;
    };
  }, []);

  useEffect(() => {
    endRef.current?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [turns, busy]);

  async function send(text: string) {
    if (!active || !text.trim() || busy) return;
    const nextTurns: Turn[] = [...turns, { role: "user", content: text.trim() }];
    setTurns(nextTurns);
    setDraft("");
    setBusy(true);
    setFailed(false);
    try {
      const result = await apiFetch<TutorChatResult>(`/roleplay/${active.slug}`, {
        method: "POST",
        body: jsonBody({ messages: nextTurns }),
      });
      if (result.ok && result.content) {
        setTurns((current) => [
          ...current,
          { role: "assistant", content: result.content },
        ]);
      } else {
        setFailed(true);
      }
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  }

  if (active) {
    return (
      <div>
        <button
          type="button"
          onClick={() => {
            setActive(null);
            setTurns([]);
          }}
          className="text-[13px] font-medium text-body underline hover:text-tangerine-dark"
        >
          {t("roleplay.back")}
        </button>
        <h1 className="mt-3 text-[24px] font-bold tracking-tight text-ink">
          {t(active.title_key as TranslationKey)}
        </h1>
        <p className="mt-1 text-[14px] text-body">
          {t(active.description_key as TranslationKey)}
        </p>

        <div className="card mt-5 flex h-[460px] flex-col p-4">
          <div className="flex-1 space-y-3 overflow-y-auto pr-1">
            {turns.length === 0 ? (
              <p className="mt-8 text-center text-[13px] text-body">
                {t("roleplay.startHint")}
              </p>
            ) : null}
            {turns.map((turn, index) => (
              <div
                key={index}
                className={`max-w-[85%] rounded-2xl px-4 py-2.5 text-[14px] leading-relaxed ${
                  turn.role === "user"
                    ? "ml-auto bg-tangerine text-white"
                    : "bg-mist text-ink"
                }`}
              >
                {turn.content}
              </div>
            ))}
            {busy ? (
              <div className="w-16 rounded-2xl bg-mist px-4 py-2.5 text-[14px] text-body">
                …
              </div>
            ) : null}
            {failed ? (
              <p className="text-[13px] text-tangerine-darker">
                {t("roleplay.providerError")}
              </p>
            ) : null}
            <div ref={endRef} />
          </div>

          <form
            onSubmit={(event) => {
              event.preventDefault();
              void send(draft);
            }}
            className="mt-3 flex gap-2 border-t border-line pt-3"
          >
            <textarea
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter" && !event.shiftKey) {
                  event.preventDefault();
                  void send(draft);
                }
              }}
              rows={1}
              placeholder={t("roleplay.placeholder")}
              aria-label={t("roleplay.placeholder")}
              className="min-h-[44px] flex-1 resize-none rounded-xl border border-line bg-white px-3 py-2.5 text-[14px] text-ink outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
            />
            <button
              type="submit"
              disabled={busy || !draft.trim()}
              className="rounded-pill bg-tangerine px-4 py-2 text-[14px] font-semibold text-white transition hover:bg-tangerine-dark disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
            >
              {t("roleplay.send")}
            </button>
          </form>
        </div>
      </div>
    );
  }

  return (
    <div>
      <p className="eyebrow mb-2">{t("roleplay.eyebrow")}</p>
      <h1 className="text-[28px] font-bold leading-[1.12] tracking-tight sm:text-[36px]">
        {t("roleplay.title")}
      </h1>
      <p className="mt-3 max-w-xl text-[15px] leading-relaxed text-body">
        {t("roleplay.subtitle")}
      </p>

      {failed && scenarios.length === 0 ? (
        <p className="card mt-6 p-8 text-center text-sm text-body">
          {t("roleplay.loadError")}
        </p>
      ) : (
        <div className="mt-6 grid gap-3 sm:grid-cols-2">
          {scenarios.map((scenario) => (
            <button
              key={scenario.slug}
              type="button"
              onClick={() => {
                setActive(scenario);
                setTurns([]);
              }}
              className="card p-5 text-left transition hover:-translate-y-0.5 hover:shadow-lift focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
            >
              <span className="text-[12px] font-semibold uppercase tracking-wide text-tangerine-dark">
                {scenario.level}
              </span>
              <p className="mt-1 text-[17px] font-semibold text-ink">
                {t(scenario.title_key as TranslationKey)}
              </p>
              <p className="mt-1 text-[13px] leading-relaxed text-body">
                {t(scenario.description_key as TranslationKey)}
              </p>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
