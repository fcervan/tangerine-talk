"use client";

import { useI18n } from "./LocaleProvider";

/* Nomes no próprio idioma: não se traduzem. */
const LANGS = ["Español", "English", "Français", "Italiano", "日本語", "Português", "中文"];

export default function Languages() {
  const { t } = useI18n();
  const row = [...LANGS, ...LANGS];
  return (
    <section id="languages" className="overflow-hidden bg-white py-20">
      <div className="mx-auto mb-10 max-w-[1200px] px-5">
        <p className="eyebrow mb-3">{t("landing.languages.eyebrow")}</p>
        <h2 className="h2">{t("landing.languages.titlePre")}<span className="hl">{t("landing.languages.titleHl")}</span>{t("landing.languages.titlePost")}</h2>
      </div>
      <div className="[mask-image:linear-gradient(90deg,transparent,#000_10%,#000_90%,transparent)]">
        <div className="marquee flex w-max gap-4">
          {row.map((l, i) => (
            <span key={i} className="rounded-pill bg-tangerine-soft px-6 py-3 text-[16px] font-medium text-ink transition-colors duration-300 hover:bg-tangerine hover:text-white">
              {l}
            </span>
          ))}
        </div>
      </div>
    </section>
  );
}
