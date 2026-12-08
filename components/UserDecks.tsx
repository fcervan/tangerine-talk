"use client";

import { useCallback, useEffect, useState } from "react";

import {
  apiFetch,
  jsonBody,
  type Deck,
  type DeckCard,
  type DeckImportResult,
  type DeckList,
  type DeckReviewResult,
} from "@/lib/api";

import { useI18n } from "./LocaleProvider";

/**
 * Baralhos próprios do usuário: criar, importar (CSV/JSON), adicionar carta,
 * revisar e apagar. Os oficiais continuam na lista do `CurriculumPanel`;
 * aqui só entram `official: false`.
 */
export default function UserDecks({ targetLanguage }: { targetLanguage: string }) {
  const { t } = useI18n();
  const [decks, setDecks] = useState<Deck[]>([]);
  const [open, setOpen] = useState<Deck | null>(null);
  const [title, setTitle] = useState("");
  const [front, setFront] = useState("");
  const [back, setBack] = useState("");
  const [example, setExample] = useState("");
  const [importText, setImportText] = useState("");
  const [importFormat, setImportFormat] = useState<"csv" | "json">("csv");
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    const data = await apiFetch<DeckList>(
      `/decks?target_language=${encodeURIComponent(targetLanguage)}`,
    );
    setDecks(data.decks.filter((deck) => !deck.official));
  }, [targetLanguage]);

  useEffect(() => {
    if (targetLanguage) void load();
  }, [load, targetLanguage]);

  async function run(action: () => Promise<string | null>) {
    setBusy(true);
    setNotice(null);
    try {
      setNotice(await action());
      await load();
    } catch {
      setNotice(t("userDecks.error"));
    } finally {
      setBusy(false);
    }
  }

  async function createDeck() {
    if (!title.trim()) return;
    await run(async () => {
      const deck = await apiFetch<Deck>("/decks", {
        method: "POST",
        body: jsonBody({ title: title.trim() }),
      });
      setTitle("");
      setOpen(await apiFetch<Deck>(`/decks/${deck.id}`));
      return t("userDecks.created");
    });
  }

  async function openDeck(deck: Deck) {
    if (open?.id === deck.id) {
      setOpen(null);
      return;
    }
    setOpen(await apiFetch<Deck>(`/decks/${deck.id}`));
  }

  async function addCard() {
    if (!open || !front.trim() || !back.trim()) return;
    await run(async () => {
      const deck = await apiFetch<Deck>(`/decks/${open.id}/cards`, {
        method: "POST",
        body: jsonBody({
          front_text: front.trim(),
          back_text: back.trim(),
          example: example.trim() || null,
        }),
      });
      setOpen(deck);
      setFront("");
      setBack("");
      setExample("");
      return t("userDecks.cardAdded");
    });
  }

  async function importCards() {
    if (!open || !importText.trim()) return;
    await run(async () => {
      const result = await apiFetch<DeckImportResult>(`/decks/${open.id}/import`, {
        method: "POST",
        body: jsonBody({ format: importFormat, content: importText }),
      });
      setOpen(result.deck);
      setImportText("");
      return t("userDecks.imported", {
        imported: result.imported,
        skipped: result.skipped,
      });
    });
  }

  async function readFile(file: File | undefined) {
    if (!file) return;
    if (file.name.endsWith(".apkg")) {
      if (!open) return;
      const form = new FormData();
      form.append("file", file);
      await run(async () => {
        const result = await apiFetch<DeckImportResult>(
          `/decks/${open.id}/import/anki`,
          { method: "POST", body: form },
        );
        setOpen(result.deck);
        return t("userDecks.imported", {
          imported: result.imported,
          skipped: result.skipped,
        });
      });
      return;
    }
    setImportText(await file.text());
    setImportFormat(file.name.endsWith(".json") ? "json" : "csv");
  }

  async function review(card: DeckCard, correct: boolean) {
    if (!open) return;
    await run(async () => {
      const result = await apiFetch<DeckReviewResult>(`/decks/${open.id}/review`, {
        method: "POST",
        body: jsonBody({ card_id: card.id, correct }),
      });
      return t("userDecks.reviewed", { xp: result.xp_earned });
    });
  }

  async function removeCard(cardId: string) {
    if (!open) return;
    await run(async () => {
      setOpen(
        await apiFetch<Deck>(`/decks/${open.id}/cards/${cardId}`, { method: "DELETE" }),
      );
      return t("userDecks.cardRemoved");
    });
  }

  async function removeDeck(deck: Deck) {
    await run(async () => {
      await apiFetch(`/decks/${deck.id}`, { method: "DELETE" });
      if (open?.id === deck.id) setOpen(null);
      return t("userDecks.deckRemoved");
    });
  }

  const inputClass =
    "w-full rounded-xl border border-line bg-white px-3 py-2 text-sm text-ink outline-none focus-visible:ring-2 focus-visible:ring-tangerine";
  const buttonClass =
    "rounded-pill bg-tangerine-soft px-4 py-2 text-sm font-semibold text-tangerine-darker transition hover:bg-tangerine-tint disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine";

  return (
    <section className="mt-8">
      <h2 className="text-lg font-semibold text-ink">{t("userDecks.title")}</h2>
      <p className="mt-1 text-xs text-body">{t("userDecks.subtitle")}</p>

      <div className="mt-4 flex flex-wrap gap-2">
        <input
          value={title}
          onChange={(event) => setTitle(event.target.value)}
          placeholder={t("userDecks.namePlaceholder")}
          aria-label={t("userDecks.namePlaceholder")}
          className={`${inputClass} max-w-xs flex-1`}
        />
        <button type="button" onClick={() => void createDeck()} disabled={busy} className={buttonClass}>
          {t("userDecks.create")}
        </button>
      </div>
      {notice ? <p aria-live="polite" className="mt-2 text-xs text-body">{notice}</p> : null}

      {decks.length === 0 ? (
        <p className="mt-4 text-sm text-body">{t("userDecks.empty")}</p>
      ) : (
        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          {decks.map((deck) => (
            <article key={deck.id} className="card p-5">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <p className="text-xs font-semibold uppercase tracking-wide text-tangerine-dark">
                    {deck.item_count} {t("curriculum.cards")}
                  </p>
                  <h3 className="mt-1 font-semibold text-ink">{deck.title}</h3>
                </div>
                <button
                  type="button"
                  onClick={() => void removeDeck(deck)}
                  disabled={busy}
                  className="text-xs font-medium text-body underline hover:text-tangerine-dark"
                >
                  {t("userDecks.delete")}
                </button>
              </div>

              <button
                type="button"
                onClick={() => void openDeck(deck)}
                className={`mt-3 ${buttonClass}`}
              >
                {open?.id === deck.id ? t("curriculum.hideCards") : t("curriculum.showCards")}
              </button>

              {open?.id === deck.id ? (
                <div className="mt-4 space-y-3">
                  {(open.cards ?? []).length === 0 ? (
                    <p className="text-xs text-body">{t("userDecks.noCards")}</p>
                  ) : (
                    <ul className="grid gap-2">
                      {(open.cards ?? []).map((card) => (
                        <li key={card.id} className="rounded-2xl bg-mist px-4 py-2 text-sm">
                          <div className="flex items-start justify-between gap-2">
                            <div>
                              <p className="font-medium text-ink">{card.front_text}</p>
                              <p className="text-xs text-body">{card.back_text}</p>
                              {card.example ? (
                                <p className="text-xs italic text-body-light">{card.example}</p>
                              ) : null}
                            </div>
                            <button
                              type="button"
                              onClick={() => void removeCard(card.id)}
                              disabled={busy}
                              aria-label={t("userDecks.removeCard")}
                              className="text-xs text-body hover:text-tangerine-dark"
                            >
                              ✕
                            </button>
                          </div>
                          <div className="mt-2 flex gap-2">
                            <button
                              type="button"
                              onClick={() => void review(card, false)}
                              disabled={busy}
                              className="rounded-pill bg-white px-3 py-1 text-xs font-medium text-body ring-1 ring-line hover:ring-tangerine"
                            >
                              {t("userDecks.missed")}
                            </button>
                            <button
                              type="button"
                              onClick={() => void review(card, true)}
                              disabled={busy}
                              className="rounded-pill bg-tangerine px-3 py-1 text-xs font-semibold text-white hover:bg-tangerine-dark"
                            >
                              {t("userDecks.knew")}
                            </button>
                          </div>
                        </li>
                      ))}
                    </ul>
                  )}

                  <div className="grid gap-2">
                    <input
                      value={front}
                      onChange={(event) => setFront(event.target.value)}
                      placeholder={t("userDecks.front")}
                      aria-label={t("userDecks.front")}
                      className={inputClass}
                    />
                    <input
                      value={back}
                      onChange={(event) => setBack(event.target.value)}
                      placeholder={t("userDecks.back")}
                      aria-label={t("userDecks.back")}
                      className={inputClass}
                    />
                    <input
                      value={example}
                      onChange={(event) => setExample(event.target.value)}
                      placeholder={t("userDecks.exampleOptional")}
                      aria-label={t("userDecks.exampleOptional")}
                      className={inputClass}
                    />
                    <button
                      type="button"
                      onClick={() => void addCard()}
                      disabled={busy || !front.trim() || !back.trim()}
                      className={buttonClass}
                    >
                      {t("userDecks.addCard")}
                    </button>
                  </div>

                  <details className="rounded-2xl border border-line p-3">
                    <summary className="cursor-pointer text-sm font-medium text-ink">
                      {t("userDecks.import")}
                    </summary>
                    <p className="mt-1 text-xs text-body">{t("userDecks.importHint")}</p>
                    <input
                      type="file"
                      accept=".csv,.json,.apkg,text/csv,application/json"
                      onChange={(event) => void readFile(event.target.files?.[0])}
                      aria-label={t("userDecks.importFile")}
                      className="mt-2 block w-full text-xs text-body"
                    />
                    <textarea
                      value={importText}
                      onChange={(event) => setImportText(event.target.value)}
                      rows={4}
                      placeholder={"Hola,Olá,\\nAdiós,Tchau"}
                      aria-label={t("userDecks.importText")}
                      className={`${inputClass} mt-2 font-mono text-xs`}
                    />
                    <div className="mt-2 flex items-center gap-2">
                      <select
                        value={importFormat}
                        onChange={(event) =>
                          setImportFormat(event.target.value as "csv" | "json")
                        }
                        aria-label={t("userDecks.importFormat")}
                        className="rounded-xl border border-line bg-white px-2 py-1.5 text-xs"
                      >
                        <option value="csv">CSV</option>
                        <option value="json">JSON</option>
                      </select>
                      <button
                        type="button"
                        onClick={() => void importCards()}
                        disabled={busy || !importText.trim()}
                        className={buttonClass}
                      >
                        {t("userDecks.importAction")}
                      </button>
                    </div>
                  </details>
                </div>
              ) : null}
            </article>
          ))}
        </div>
      )}
    </section>
  );
}
