import { expect, test } from "@playwright/test";

import { login } from "./helpers";

/**
 * Baralhos próprios na tela da trilha: criar, adicionar carta, importar CSV,
 * revisar e apagar. O baralho é apagado no fim para não sujar o banco.
 */
test.describe("baralhos próprios", () => {
  test("cria, importa, revisa e apaga um baralho", async ({ page }) => {
    await login(page);
    await page.goto("/curriculum");

    const name = `E2E ${Date.now()}`;
    await page.getByLabel("Nome do baralho").fill(name);
    await page.getByRole("button", { name: "Criar baralho" }).click();

    const card = page.locator("article").filter({ hasText: name });
    await expect(card).toBeVisible();
    await expect(page.getByText("Baralho criado.")).toBeVisible();

    // Criar já abre o baralho, então os campos de carta aparecem direto.
    await card.getByLabel("Frente (ex.: Hola)").fill("Hola");
    await card.getByLabel("Verso (ex.: Olá)").fill("Olá");
    await card.getByRole("button", { name: "Adicionar carta" }).click();
    await expect(card.getByText("Olá")).toBeVisible();

    await card.getByText("Importar cartas").click();
    await card.getByLabel("Conteúdo para importar").fill("Adiós,Tchau\nGracias,Obrigado");
    await card.getByRole("button", { name: "Importar", exact: true }).click();
    await expect(page.getByText(/2 carta\(s\) importada\(s\)/)).toBeVisible();
    await expect(card.getByText("Tchau")).toBeVisible();

    await card.getByRole("button", { name: "Acertei" }).first().click();
    await expect(page.getByText(/Revisado: \+\d+ XP\./)).toBeVisible();

    await card.getByRole("button", { name: "Apagar" }).click();
    await expect(page.getByText("Baralho apagado.")).toBeVisible();
    await expect(page.locator("article").filter({ hasText: name })).toHaveCount(0);
  });
});
