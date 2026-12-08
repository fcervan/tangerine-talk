"use client";

import { useCallback, useEffect, useState } from "react";

import { useI18n } from "@/components/LocaleProvider";
import { ArrowIcon, CheckIcon, CloseIcon, RotateIcon, SparkleIcon } from "@/components/icons";
import Mascot from "@/components/Mascot";
import TestingPractice from "@/components/practice/TestingPractice";
import ProgressBar from "@/components/ui/ProgressBar";
import RichText from "@/components/ui/RichText";
import {
  apiFetch,
  jsonBody,
  type Deck,
  type DeckList,
  type DeckReviewResult,
} from "@/lib/api";

import { useDashboard } from "../app/DashboardProvider";

const CONFETTI = [0, 1, 2, 3, 4, 5];

function DeckCardsPractice() {
  const { t } = useI18n();
  const { dashboard, reload } = useDashboard();
  const [decks, setDecks] = useState<Deck[]>([]);
  const [deck, setDeck] = useState<Deck | null>(null);
  const [status, setStatus] = useState<"loading" | "ready" | "empty" | "error">("loading");
  const [index, setIndex] = useState(0);
  const [flipped, setFlipped] = useState(false);
  const [right, setRight] = useState(0);
  const [wrong, setWrong] = useState(0);
  const [streak, setStreak] = useState(0);
  const [xp, setXp] = useState(0);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  const loadDeck = useCallback(
    async (deckId: string) => {
      setStatus("loading");
      setFailed(false);
      try {
        const detail = await apiFetch<Deck>(`/decks/${deckId}`);
        setDeck(detail);
        setIndex(0);
        setFlipped(false);
        setRight(0);
        setWrong(0);
        setStreak(0);
        setXp(0);
        setStatus(detail.items && detail.items.length > 0 ? "ready" : "empty");
      } catch {
        setStatus("error");
      }
    },
    [],
  );

  useEffect(() => {
    let active = true;
    apiFetch<DeckList>("/decks")
      .then((data) => {
        if (!active) return;
        setDecks(data.decks);
        if (data.decks.length === 0) {
          setStatus("empty");
          return;
        }
        void loadDeck(data.decks[0].id);
      })
      .catch(() => {
        if (active) setStatus("error");
      });
    return () => {
      active = false;
    };
  }, [loadDeck]);

  const items = deck?.items ?? [];
  const card = items[index];
  const done = deck !== null && index >= items.length;

  async function answer(correct: boolean) {
    if (!deck || !card || busy) return;
    setBusy(true);
    setFailed(false);
    const nextStreak = correct ? streak + 1 : 0;
    try {
      const result = await apiFetch<DeckReviewResult>(`/decks/${deck.id}/review`, {
        method: "POST",
        body: jsonBody({ item_id: card.id, correct, streak: nextStreak }),
      });
      setStreak(nextStreak);
      if (correct) setRight((value) => value + 1);
      else setWrong((value) => value + 1);
      setXp((value) => value + result.xp_earned);
      setFlipped(false);
      setIndex((value) => value + 1);
      reload();
    } catch {
      // Sem resposta da API a carta continua virada para tentar de novo:
      // avançar aqui perderia silenciosamente a revisão e o agendamento SRS.
      setFailed(true);
    } finally {
      setBusy(false);
    }
  }

  if (status !== "ready" || !deck) {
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
          {t(status === "error" ? "practice.error" : "practice.cards.empty")}
        </p>
        <button
          type="button"
          onClick={() => {
            void apiFetch<DeckList>("/decks")
              .then((data) => {
                setDecks(data.decks);
                if (data.decks[0]) void loadDeck(data.decks[0].id);
                else setStatus("empty");
              })
              .catch(() => setStatus("error"));
          }}
          className="mt-5 rounded-pill bg-tangerine-soft px-5 py-2.5 text-sm font-semibold text-tangerine-darker"
        >
          {t("practice.retry")}
        </button>
      </div>
    );
  }

  return (
    <div>
      <div className="mb-2 flex items-center justify-between text-[13px] text-body">
        <span>
          {t("practice.cards.deck", { title: deck.title, level: deck.level })}
        </span>
        <span className="font-semibold">
          {t("practice.cards.position", {
            current: Math.min(index + 1, items.length),
            total: items.length,
          })}
        </span>
      </div>
      <div className="mb-6">
        <ProgressBar
          value={items.length > 0 ? index / items.length : 0}
          label={t("practice.cards.position", { current: index, total: items.length })}
        />
      </div>

      {decks.length > 1 ? (
        <div className="mb-5 flex flex-wrap gap-2">
          {decks.map((option) => (
            <button
              key={option.id}
              type="button"
              onClick={() => void loadDeck(option.id)}
              className={`rounded-pill px-4 py-1.5 text-[13px] font-medium transition ${
                option.id === deck.id
                  ? "bg-tangerine text-white"
                  : "bg-white text-body ring-1 ring-line hover:bg-tangerine-soft"
              }`}
            >
              {option.title}
            </button>
          ))}
        </div>
      ) : null}

      <div className="mb-6">
        <p className="eyebrow mb-2">{t("practice.cards.eyebrow")}</p>
        <h1 className="text-[28px] font-bold leading-[1.12] tracking-tight sm:text-[36px]">
          <RichText text={t("practice.cards.title")} />
        </h1>
        <p className="mt-3 max-w-xl text-[15px] leading-relaxed text-body">
          {t("practice.cards.subtitle")}
        </p>
      </div>

      {done || !card ? (
        <div className="card relative mx-auto max-w-md overflow-hidden p-8 text-center">
          {CONFETTI.map((piece) => (
            <SparkleIcon
              key={piece}
              size={18}
              className="anim-pop absolute text-tangerine"
              style={{ left: `${15 + piece * 14}%`, top: "55%", animationDelay: `${piece * 90}ms` }}
            />
          ))}
          <Mascot size={88} className="mx-auto" />
          <h2 className="mt-4 text-[24px] font-bold">{t("practice.cards.doneTitle")}</h2>
          <p className="mt-1 text-[15px] text-body">{t("practice.cards.doneXp", { xp })}</p>
          <div className="mt-6 grid grid-cols-2 gap-4">
            <div className="rounded-[20px] bg-tangerine-soft p-4">
              <p className="text-[38px] font-bold leading-none text-tangerine-darker">{right}</p>
              <p className="mt-1 text-[13px] text-body">{t("practice.cards.hits")}</p>
            </div>
            <div className="rounded-[20px] bg-mist p-4">
              <p className="text-[38px] font-bold leading-none text-ink">{wrong}</p>
              <p className="mt-1 text-[13px] text-body">{t("practice.cards.review")}</p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => {
              setIndex(0);
              setRight(0);
              setWrong(0);
              setStreak(0);
              setXp(0);
              setFlipped(false);
            }}
            className="mt-6 inline-flex items-center gap-2 rounded-pill bg-tangerine-dark px-6 py-3 text-[15px] font-semibold text-white shadow-cta"
          >
            <RotateIcon size={16} />
            {t("practice.cards.again")}
          </button>
        </div>
      ) : (
        <div className="mx-auto max-w-md">
          <button
            type="button"
            onClick={() => setFlipped((value) => !value)}
            aria-label={flipped ? t("practice.cards.backAria") : t("practice.cards.flipAria")}
            className="flip-3d block h-[340px] w-full focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
          >
            <div
              className={`preserve-3d relative h-full w-full transition-transform duration-500 motion-reduce:transition-none ${
                flipped ? "[transform:rotateY(180deg)]" : ""
              }`}
            >
              <div
                aria-hidden={flipped}
                className="backface-hidden absolute inset-0 flex flex-col items-center justify-center rounded-[28px] border border-line bg-white p-8 text-center shadow-card"
              >
                <span className="mb-6 rounded-pill bg-tangerine-soft px-4 py-2 text-[12px] font-semibold uppercase tracking-[0.12em] text-tangerine-darker">
                  {t("practice.cards.frontBadge")}
                </span>
                <p className="text-[30px] font-bold leading-tight">{card.gloss}</p>
                <p className="mt-8 text-[13px] text-body-light">{t("practice.cards.tapToFlip")}</p>
              </div>
              <div
                aria-hidden={!flipped}
                className="backface-hidden absolute inset-0 flex flex-col items-center justify-center rounded-[28px] bg-gradient-to-br from-tangerine-light via-tangerine to-tangerine-dark p-8 text-center text-white shadow-cta [transform:rotateY(180deg)]"
              >
                <span className="mb-6 text-[12px] font-semibold uppercase tracking-[0.12em] opacity-80">
                  {t("practice.cards.answerLabel")}
                </span>
                <p className="text-[30px] font-bold leading-tight">{card.front_text}</p>
                {card.example ? (
                  <p className="mt-5 text-[15px] leading-relaxed opacity-90">{card.example}</p>
                ) : null}
              </div>
            </div>
          </button>

          {flipped ? (
            <div className="mt-6 grid grid-cols-2 gap-3">
              <button
                type="button"
                onClick={() => void answer(false)}
                disabled={busy}
                className="inline-flex items-center justify-center gap-2 rounded-pill bg-mist px-5 py-3.5 text-[15px] font-semibold text-ink transition hover:bg-line disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
              >
                <CloseIcon size={18} />
                {t("practice.cards.wrong")}
              </button>
              <button
                type="button"
                onClick={() => void answer(true)}
                disabled={busy}
                className="inline-flex items-center justify-center gap-2 rounded-pill bg-tangerine px-5 py-3.5 text-[15px] font-semibold text-white shadow-cta transition hover:bg-tangerine-dark disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
              >
                <CheckIcon size={18} />
                {t("practice.cards.right")}
              </button>
            </div>
          ) : (
            <p className="mt-6 text-center text-[13px] text-body-light">
              {t(right === 1 ? "practice.cards.statsOne" : "practice.cards.stats", {
                right,
                review: wrong,
              })}
            </p>
          )}
          {failed ? (
            <p role="alert" className="mt-4 text-center text-[13px] text-body">
              {t("practice.saveFailed")}
            </p>
          ) : null}
        </div>
      )}

      {dashboard?.xp ? (
        <p className="mt-6 text-center text-[12px] text-body-light">
          {t("shell.remaining", {
            xp: Math.max(0, dashboard.xp.goal - dashboard.xp.today),
          })}
        </p>
      ) : null}
    </div>
  );
}

/** Testes da lição e revisão de vocabulário dividem a mesma tela /cartas. */
export default function CardsPractice() {
  const { t } = useI18n();
  const [mode, setMode] = useState<"exercises" | "review">("exercises");

  return (
    <div>
      <div
        className="mb-6 inline-flex rounded-pill bg-white p-1 shadow-card"
        aria-label={t("practice.cards.modeAria")}
      >
        {(["exercises", "review"] as const).map((option) => (
          <button
            key={option}
            type="button"
            aria-pressed={mode === option}
            onClick={() => setMode(option)}
            className={`rounded-pill px-4 py-2 text-[13px] font-semibold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine ${
              mode === option
                ? "bg-tangerine text-white"
                : "text-body hover:bg-tangerine-soft hover:text-tangerine-darker"
            }`}
          >
            {t(option === "exercises" ? "practice.cards.exercisesTab" : "practice.cards.reviewTab")}
          </button>
        ))}
      </div>
      {mode === "exercises" ? <TestingPractice /> : <DeckCardsPractice />}
    </div>
  );
}
