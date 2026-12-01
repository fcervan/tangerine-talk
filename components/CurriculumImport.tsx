"use client";

import { useState } from "react";

import { apiFetch, type CurriculumImportResult } from "@/lib/api";

import { useI18n } from "./LocaleProvider";

type SourceMode = "file" | "text" | "url";

interface Props {
  targetLanguage: string;
  level: string;
  uiLanguage: string;
  value: CurriculumImportResult | null;
  onChange: (value: CurriculumImportResult | null) => void;
}

const inputClass =
  "mt-1.5 w-full rounded-xl border border-line bg-white px-4 py-3 text-sm text-ink placeholder:text-body/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine";

const chipClass = (active: boolean) =>
  `rounded-pill border px-4 py-2 text-sm font-medium transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine ${
    active
      ? "border-tangerine bg-tangerine-tint text-tangerine-dark"
      : "border-line bg-white text-body hover:border-tangerine"
  }`;

export default function CurriculumImport({
  targetLanguage,
  level,
  uiLanguage,
  value,
  onChange,
}: Props) {
  const { t } = useI18n();
  const [mode, setMode] = useState<SourceMode>("file");
  const [file, setFile] = useState<File | null>(null);
  const [text, setText] = useState("");
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function extract() {
    setError(null);
    setSaved(false);
    if (mode === "file" && !file) {
      setError(t("curriculum.fileRequired"));
      return;
    }
    if (mode === "text" && text.trim().length < 40) {
      setError(t("curriculum.textShort"));
      return;
    }
    if (mode === "url" && !/^https?:\/\//i.test(url.trim())) {
      setError(t("curriculum.urlInvalid"));
      return;
    }
    if (mode === "file" && file && file.size > 5 * 1024 * 1024) {
      setError(t("curriculum.fileTooLarge"));
      return;
    }

    setBusy(true);
    try {
      let result: CurriculumImportResult;
      if (mode === "file" && file) {
        const form = new FormData();
        form.append("file", file);
        form.append("target_language", targetLanguage);
        form.append("level", level);
        form.append("ui_language", uiLanguage);
        result = await apiFetch<CurriculumImportResult>("/me/curriculum/file", {
          method: "POST",
          body: form,
        });
      } else {
        result = await apiFetch<CurriculumImportResult>(
          mode === "text" ? "/me/curriculum/text" : "/me/curriculum/url",
          {
            method: "POST",
            body: JSON.stringify({
              ...(mode === "text" ? { text } : { url: url.trim() }),
              target_language: targetLanguage,
              level,
              ui_language: uiLanguage,
            }),
          },
        );
      }
      onChange(result);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : t("common.genericError"));
    } finally {
      setBusy(false);
    }
  }

  function editUnit(index: number, field: "title" | "goal", next: string) {
    if (!value) return;
    const units = value.outline.units.map((unit, position) =>
      position === index ? { ...unit, [field]: next } : unit,
    );
    onChange({ ...value, outline: { ...value.outline, units } });
    setSaved(false);
  }

  async function saveOutline() {
    if (!value) return;
    setSaving(true);
    setError(null);
    try {
      const result = await apiFetch<CurriculumImportResult>(
        `/me/curriculum/${value.document_id}`,
        {
          method: "PATCH",
          body: JSON.stringify({ outline: value.outline }),
        },
      );
      onChange({ ...result, outline_source: "llm" });
      setSaved(true);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : t("common.genericError"));
    } finally {
      setSaving(false);
    }
  }

  if (value) {
    return (
      <div className="space-y-4">
        <div className="rounded-2xl bg-tangerine-soft p-4">
          <p className="text-sm font-semibold text-ink">{value.outline.title}</p>
          <p className="mt-1 text-xs text-body">
            {t("curriculum.extracted", { count: value.extracted_chars })} ·{" "}
            {value.outline_source === "llm"
              ? t("curriculum.sourceLlm")
              : t("curriculum.sourceHeuristic")}
          </p>
          {value.outline.summary ? (
            <p className="mt-2 text-xs text-body">{value.outline.summary}</p>
          ) : null}
        </div>

        {value.warnings.length > 0 ? (
          <ul className="space-y-1 rounded-2xl bg-amber-50 p-4 text-xs text-amber-800">
            {value.warnings.map((warning) => (
              <li key={warning}>• {warning}</li>
            ))}
          </ul>
        ) : null}

        <div>
          <label htmlFor="outline-title" className="text-sm font-medium text-ink">
            {t("curriculum.outlineTitle")}
          </label>
          <input
            id="outline-title"
            value={value.outline.title}
            onChange={(event) =>
              onChange({
                ...value,
                outline: { ...value.outline, title: event.target.value },
              })
            }
            className={inputClass}
          />
          <p className="mt-1.5 text-xs text-body">{t("curriculum.outlineHelp")}</p>
        </div>

        <div className="space-y-3">
          {value.outline.units.map((unit, index) => (
            <div key={unit.slug} className="rounded-2xl border border-line p-4">
              <p className="text-xs font-medium uppercase tracking-wide text-body">
                {t("curriculum.unitLabel", { number: index + 1 })}
              </p>
              <input
                aria-label={t("curriculum.unitTitleLabel", { number: index + 1 })}
                value={unit.title}
                onChange={(event) => editUnit(index, "title", event.target.value)}
                className={inputClass}
              />
              <input
                aria-label={t("curriculum.unitGoalLabel", { number: index + 1 })}
                value={unit.goal}
                onChange={(event) => editUnit(index, "goal", event.target.value)}
                className={inputClass}
              />
            </div>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            onClick={() => void saveOutline()}
            disabled={saving}
            className="rounded-pill bg-tangerine px-5 py-2.5 text-sm font-semibold text-white shadow-cta transition hover:bg-tangerine-dark disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine focus-visible:ring-offset-2"
          >
            {saving ? t("curriculum.saving") : t("curriculum.save")}
          </button>
          <button
            type="button"
            onClick={() => {
              onChange(null);
              setSaved(false);
            }}
            className="rounded-pill border border-line px-5 py-2.5 text-sm font-medium text-body transition hover:border-tangerine focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
          >
            {t("curriculum.change")}
          </button>
          {saved ? (
            <span role="status" className="text-xs font-medium text-green-700">
              {t("curriculum.saved")}
            </span>
          ) : (
            <span role="status" className="text-xs font-medium text-green-700">
              {t("curriculum.ready")}
            </span>
          )}
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-2">
        {(["file", "text", "url"] as const).map((option) => (
          <button
            key={option}
            type="button"
            aria-pressed={mode === option}
            onClick={() => {
              setMode(option);
              setError(null);
            }}
            className={chipClass(mode === option)}
          >
            {t(option === "file" ? "curriculum.file" : option === "text" ? "curriculum.text" : "curriculum.url")}
          </button>
        ))}
      </div>

      {mode === "file" ? (
        <div>
          <label htmlFor="curriculum-file" className="text-sm font-medium text-ink">
            {t("curriculum.fileLabel")}
          </label>
          <input
            id="curriculum-file"
            type="file"
            accept=".pdf,.docx,.txt,.md,text/plain,application/pdf"
            onChange={(event) => setFile(event.target.files?.[0] ?? null)}
            className="mt-1.5 block w-full rounded-xl border border-line bg-white px-4 py-3 text-sm text-body file:mr-3 file:rounded-pill file:border-0 file:bg-tangerine-tint file:px-4 file:py-2 file:text-sm file:font-medium file:text-tangerine-dark focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
          />
          <p className="mt-1.5 text-xs text-body">{t("curriculum.fileHelp")}</p>
        </div>
      ) : null}

      {mode === "text" ? (
        <div>
          <label htmlFor="curriculum-text" className="text-sm font-medium text-ink">
            {t("curriculum.textLabel")}
          </label>
          <textarea
            id="curriculum-text"
            rows={8}
            value={text}
            onChange={(event) => setText(event.target.value)}
            placeholder={t("curriculum.textPlaceholder")}
            className={inputClass}
          />
        </div>
      ) : null}

      {mode === "url" ? (
        <div>
          <label htmlFor="curriculum-url" className="text-sm font-medium text-ink">
            {t("curriculum.urlLabel")}
          </label>
          <input
            id="curriculum-url"
            type="url"
            value={url}
            onChange={(event) => setUrl(event.target.value)}
            placeholder="https://exemplo.com/plano-de-estudos"
            className={inputClass}
          />
          <p className="mt-1.5 text-xs text-body">{t("curriculum.urlHelp")}</p>
        </div>
      ) : null}

      {error ? (
        <p role="alert" className="rounded-xl bg-red-50 px-4 py-3 text-sm text-red-700">
          {error}
        </p>
      ) : null}

      <div className="space-y-2">
        <button
          type="button"
          onClick={() => void extract()}
          disabled={busy}
          className="rounded-pill bg-tangerine px-6 py-2.5 text-sm font-semibold text-white shadow-cta transition hover:bg-tangerine-dark disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine focus-visible:ring-offset-2"
        >
          {busy ? t("curriculum.extracting") : t("curriculum.extract")}
        </button>
        <p className="text-xs text-body">{t("curriculum.extractHelp")}</p>
      </div>
    </div>
  );
}
