"use client";

import { useEffect, useState } from "react";

import { useI18n } from "@/components/LocaleProvider";
import { apiFetch, type ProgressSummary } from "@/lib/api";
import type { TranslationKey } from "@/lib/i18n";

const SKILL_KEYS: Record<string, TranslationKey> = {
  speaking: "progressPage.skills.speaking",
  listening: "progressPage.skills.listening",
  writing: "progressPage.skills.writing",
  testing: "progressPage.skills.testing",
};

/** Progresso detalhado: acerto e tempo por habilidade, tudo do próprio aluno. */
export default function ProgressPage() {
  const { t, dictionaryLocale } = useI18n();
  const [data, setData] = useState<ProgressSummary | null>(null);

  useEffect(() => {
    let active = true;
    apiFetch<ProgressSummary>("/me/progress")
      .then((result) => {
        if (active) setData(result);
      })
      .catch(() => {
        if (active) setData(null);
      });
    return () => {
      active = false;
    };
  }, []);

  const minutes = Math.round((data?.total_seconds ?? 0) / 60);

  return (
    <div>
      <p className="eyebrow mb-2">{t("progressPage.eyebrow")}</p>
      <h1 className="text-[28px] font-bold leading-[1.12] tracking-tight sm:text-[36px]">
        {t("progressPage.title")}
      </h1>
      <p className="mt-3 max-w-xl text-[15px] leading-relaxed text-body">
        {t("progressPage.subtitle")}
      </p>

      {data === null ? (
        <p className="mt-8 text-sm text-body">{t("common.loading")}</p>
      ) : data.total_attempts === 0 ? (
        <p className="card mt-6 p-8 text-center text-sm text-body">
          {t("progressPage.empty")}
        </p>
      ) : (
        <>
          <div className="mt-6 grid gap-3 sm:grid-cols-3">
            {[
              { label: t("progressPage.accuracy"), value: `${data.accuracy}%` },
              { label: t("progressPage.attempts"), value: String(data.total_attempts) },
              { label: t("progressPage.time"), value: `${minutes} min` },
            ].map((card) => (
              <div key={card.label} className="card p-5">
                <p className="text-[12px] font-semibold uppercase tracking-wide text-body">
                  {card.label}
                </p>
                <p className="mt-1 text-[30px] font-bold leading-none text-tangerine-darker">
                  {card.value}
                </p>
              </div>
            ))}
          </div>

          <div className="card mt-4 p-5">
            <h2 className="text-[16px] font-semibold text-ink">
              {t("progressPage.bySkill")}
            </h2>
            <ul className="mt-4 space-y-4">
              {data.skills.map((skill) => (
                <li key={skill.skill}>
                  <div className="flex items-center justify-between text-[14px]">
                    <span className="font-medium text-ink">
                      {t(SKILL_KEYS[skill.skill] ?? "progressPage.skills.other")}
                    </span>
                    <span className="text-body">
                      {skill.accuracy}% · {skill.correct}/{skill.attempts} ·{" "}
                      {skill.avg_seconds.toLocaleString(dictionaryLocale, {
                        maximumFractionDigits: 1,
                      })}
                      s
                    </span>
                  </div>
                  <div className="mt-1.5 h-2 overflow-hidden rounded-full bg-mist">
                    <div
                      className="h-full rounded-full bg-gradient-to-r from-tangerine-light to-tangerine-dark"
                      style={{ width: `${skill.accuracy}%` }}
                    />
                  </div>
                </li>
              ))}
            </ul>
          </div>
        </>
      )}
    </div>
  );
}
