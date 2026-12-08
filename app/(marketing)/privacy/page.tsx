import type { Metadata } from "next";
import { cookies } from "next/headers";

import ConsentPreferences from "@/components/ConsentPreferences";
import Footer from "@/components/Footer";
import Navbar from "@/components/Navbar";
import {
  DEFAULT_LOCALE,
  normalizeLocale,
  resolveDictionaryLocale,
  translate,
  type TranslationKey,
} from "@/lib/i18n";

function currentLocale(): string {
  return resolveDictionaryLocale(
    normalizeLocale(cookies().get("tt_locale")?.value ?? DEFAULT_LOCALE),
  );
}

export function generateMetadata(): Metadata {
  const locale = currentLocale();
  return {
    title: translate(locale, "landing.privacyPage.metaTitle"),
    description: translate(locale, "landing.privacyPage.metaDescription"),
  };
}

const SECTIONS: { titleKey: TranslationKey; itemKeys: TranslationKey[] }[] = [
  {
    titleKey: "landing.privacyPage.sections.account.title",
    itemKeys: [
      "landing.privacyPage.sections.account.i1",
      "landing.privacyPage.sections.account.i2",
      "landing.privacyPage.sections.account.i3",
    ],
  },
  {
    titleKey: "landing.privacyPage.sections.notStored.title",
    itemKeys: [
      "landing.privacyPage.sections.notStored.i1",
      "landing.privacyPage.sections.notStored.i2",
      "landing.privacyPage.sections.notStored.i3",
    ],
  },
  {
    titleKey: "landing.privacyPage.sections.analytics.title",
    itemKeys: [
      "landing.privacyPage.sections.analytics.i1",
      "landing.privacyPage.sections.analytics.i2",
      "landing.privacyPage.sections.analytics.i3",
    ],
  },
  {
    titleKey: "landing.privacyPage.sections.providers.title",
    itemKeys: [
      "landing.privacyPage.sections.providers.i1",
      "landing.privacyPage.sections.providers.i2",
    ],
  },
  {
    titleKey: "landing.privacyPage.sections.rights.title",
    itemKeys: [
      "landing.privacyPage.sections.rights.i1",
      "landing.privacyPage.sections.rights.i2",
    ],
  },
];

export default function PrivacyPage() {
  const locale = currentLocale();
  const t = (key: TranslationKey) => translate(locale, key);

  return (
    <>
      <Navbar />
      <div className="bg-mist">
        <div className="mx-auto max-w-[900px] px-5 py-16 sm:py-20">
          <p className="eyebrow">{t("landing.privacyPage.eyebrow")}</p>
          <h1 className="mt-3 text-[34px] font-bold leading-[1.1] tracking-tight text-ink sm:text-[44px]">
            {t("landing.privacyPage.titlePre")}
            <span className="hl">{t("landing.privacyPage.titleHl")}</span>
            {t("landing.privacyPage.titlePost")}
          </h1>
          <p className="mt-4 max-w-2xl text-[16px] leading-relaxed text-body">
            {t("landing.privacyPage.intro")}
          </p>

          <div className="mt-10 space-y-4">
            {SECTIONS.map((section) => (
              <section key={section.titleKey} className="card p-6 sm:p-8">
                <h2 className="text-[20px] font-semibold text-ink">{t(section.titleKey)}</h2>
                <ul className="mt-3 space-y-2">
                  {section.itemKeys.map((key) => (
                    <li
                      key={key}
                      className="flex gap-3 text-[15px] leading-relaxed text-body"
                    >
                      <span aria-hidden className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-tangerine" />
                      {t(key)}
                    </li>
                  ))}
                </ul>
                {section.titleKey === "landing.privacyPage.sections.analytics.title" ? (
                  <ConsentPreferences />
                ) : null}
              </section>
            ))}
          </div>

          <p className="mt-8 text-[13px] text-body">
            {t("landing.privacyPage.updated")}{" "}
            <a
              href="https://github.com/fcervan/tangerine-talk"
              target="_blank"
              rel="noopener noreferrer"
              className="font-medium text-tangerine-dark underline"
            >
              github.com/fcervan/tangerine-talk
            </a>
            .
          </p>
        </div>
      </div>
      <Footer />
    </>
  );
}
