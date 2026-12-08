"use client";

import Logo from "./Logo";
import { useI18n } from "./LocaleProvider";

export default function Footer() {
  const { t } = useI18n();
  const year = new Date().getFullYear();
  return (
    <footer className="border-t border-line bg-white">
      <div className="mx-auto flex max-w-[1200px] flex-col items-start justify-between gap-6 px-5 py-10 sm:flex-row sm:items-center">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:gap-6 w-full">
          <Logo size={34} />
          <nav className="flex flex-wrap items-center gap-4 text-[13px] text-body">
            <a href="/login" className="hover:text-tangerine">{t("landing.footer.login")}</a>
            <a href="/cadastro" className="hover:text-tangerine">{t("landing.footer.signup")}</a>
            <a href="/terms" className="hover:text-tangerine">{t("landing.footer.terms")}</a>
            <a href="/privacy" className="hover:text-tangerine">{t("landing.footer.privacy")}</a>
            <a href="https://github.com/fcervan/tangerine-talk" target="_blank" rel="noopener noreferrer" className="hover:text-tangerine">GitHub</a>
          </nav>
        </div>
        <p className="text-[13px] text-body">© {year} Tangerine Talk. {t("landing.footer.tagline")}</p>
      </div>
    </footer>
  );
}
