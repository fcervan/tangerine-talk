import { expect, test } from "@playwright/test";

import { login } from "./helpers";

/** Fase 15: trilha abre o player e a prévia aparece na própria lição. */
test.describe("trilha", () => {
  test("abrir lição leva ao player e a prévia abre inline", async ({ page }) => {
    await login(page);
    await page.goto("/curriculum");

    const start = page.getByRole("link", { name: "Iniciar lição" }).first();
    await expect(start).toBeVisible();
    const href = await start.getAttribute("href");
    expect(href).toMatch(/^\/lesson\//);

    await page.getByRole("button", { name: "Prévia", exact: true }).first().click();
    await expect(page.getByText("Prévia do conteúdo da lição.")).toBeVisible();
    await expect(page.getByText("Carregando prévia…")).toHaveCount(0);

    await start.click();
    await expect(page).toHaveURL(new RegExp(`${href}$`));
  });
});
