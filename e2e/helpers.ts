import { expect, type Page } from "@playwright/test";

/** Utilidades compartilhadas pelos specs (usuário semeado e consentimento). */

export const EMAIL = process.env.E2E_EMAIL ?? "player-teste@example.com";
export const PASSWORD = process.env.E2E_PASSWORD ?? "senha-forte-de-teste";

/**
 * Marca o analytics como recusado antes de qualquer navegação.
 *
 * Sem isso o banner de consentimento aparece no rodapé de todas as telas e
 * pode cobrir botões que os testes clicam. O banner tem teste próprio em
 * `analytics.spec.ts`.
 */
export async function disableAnalytics(page: Page): Promise<void> {
  await page.addInitScript(() => {
    try {
      window.localStorage.setItem("tt_analytics_consent_v1", "denied");
    } catch {
      // about:blank não tem origem; o script roda de novo nas páginas reais.
    }
  });
}

export async function login(page: Page): Promise<void> {
  await disableAnalytics(page);
  await page.goto("/login");
  await page.getByLabel("E-mail").fill(EMAIL);
  await page.getByLabel("Senha").fill(PASSWORD);
  await page.getByRole("button", { name: "Entrar" }).click();
  await expect(page).toHaveURL(/\/app$/);
}

export async function expectNoOverflow(page: Page, label: string): Promise<void> {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow, `${label} estourou ${overflow}px na horizontal`).toBeLessThanOrEqual(0);
}
