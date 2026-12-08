"use client";

import { motion } from "framer-motion";
import { EarIcon, MicIcon, PenIcon, TestIcon } from "./icons";
import { EASE } from "@/lib/ease";
import { useI18n } from "./LocaleProvider";
import type { TranslationKey } from "@/lib/i18n";

const ITEMS: { icon: typeof MicIcon; titleKey: TranslationKey; textKey: TranslationKey }[] = [
  { icon: MicIcon, titleKey: "landing.features.items.speaking.title", textKey: "landing.features.items.speaking.text" },
  { icon: EarIcon, titleKey: "landing.features.items.listening.title", textKey: "landing.features.items.listening.text" },
  { icon: PenIcon, titleKey: "landing.features.items.writing.title", textKey: "landing.features.items.writing.text" },
  { icon: TestIcon, titleKey: "landing.features.items.testing.title", textKey: "landing.features.items.testing.text" },
];

export default function Features() {
  const { t } = useI18n();
  return (
    <section id="features" className="bg-white pb-24">
      <div className="mx-auto max-w-[1200px] px-5">
        <div className="mb-10 max-w-xl">
          <p className="eyebrow mb-3">{t("landing.features.eyebrow")}</p>
          <h2 className="h2">{t("landing.features.titlePre")}<span className="hl">{t("landing.features.titleHl")}</span>{t("landing.features.titlePost")}</h2>
        </div>
        <div className="grid gap-6 sm:grid-cols-2 lg:grid-cols-4">
          {ITEMS.map(({ icon: Icon, titleKey, textKey }, i) => (
            <motion.div
              key={titleKey}
              initial={{ opacity: 0, y: 28 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true, margin: "-60px" }}
              transition={{ duration: 0.8, ease: EASE, delay: i * 0.08 }}
              whileHover={{ y: -4 }}
              className="card p-7"
            >
              <span className="mb-5 flex h-12 w-12 items-center justify-center rounded-2xl bg-tangerine-soft text-tangerine"><Icon size={24} /></span>
              <h3 className="mb-2 text-[18px] font-semibold text-ink">{t(titleKey)}</h3>
              <p className="text-[14px] leading-relaxed text-body">{t(textKey)}</p>
            </motion.div>
          ))}
        </div>
      </div>
    </section>
  );
}
