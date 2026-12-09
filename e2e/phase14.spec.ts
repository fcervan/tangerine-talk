import { expect, test } from "@playwright/test";

import { login } from "./helpers";

/** Fase 14: inbox de notificações, lembrete e temporada da liga na home. */
test.describe("notificações e liga", () => {
  test("o sino abre o inbox com o lembrete e a home mostra a temporada", async ({
    page,
  }) => {
    await login(page);

    await expect(page.getByText(/Temporada \d+ · semana \d+ de 4/)).toBeVisible();

    const bell = page.locator('summary[aria-label="Notificações"]:visible').first();
    await bell.click();
    await expect(page.getByText("Notificações").first()).toBeVisible();
    await expect(page.getByText("Lembrete diário (19h)")).toBeVisible();
    await expect(
      page.locator('input[type="checkbox"]').first(),
    ).toBeVisible();
  });
});
