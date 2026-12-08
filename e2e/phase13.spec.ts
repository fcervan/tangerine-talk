import { expect, test } from "@playwright/test";

import { login } from "./helpers";

/** Fase 13: telas novas acessíveis pela conta (revisão, progresso, nivelamento, cenários). */
test.describe("revisão, progresso, nivelamento e cenários", () => {
  test("as telas novas abrem com conteúdo real", async ({ page }) => {
    await login(page);

    await page.goto("/revisao");
    await expect(page.getByRole("heading", { name: "Caderno de erros" })).toBeVisible();

    await page.goto("/progresso");
    await expect(page.getByRole("heading", { name: "Como você está indo" })).toBeVisible();

    await page.goto("/placement");
    await expect(page.getByRole("heading", { name: "Descubra seu nível" })).toBeVisible();

    await page.goto("/roleplay");
    await expect(
      page.getByRole("heading", { name: "Converse em situações reais" }),
    ).toBeVisible();
    await expect(page.getByRole("button", { name: /No café/ })).toBeVisible();

    // Cenário abre a conversa sem provedor: a tela continua utilizável.
    await page.getByRole("button", { name: /No café/ }).click();
    await expect(page.getByText("No café", { exact: true })).toBeVisible();
    await expect(page.getByLabel("Escreva sua fala…")).toBeVisible();
  });
});
