import { expect, test } from "@playwright/test";

import { expectNoOverflow, login } from "./helpers";

test.describe("fluxo público", () => {
  test("a landing carrega em 390px sem overflow", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 900 });
    await page.goto("/");
    await expect(page.getByRole("heading", { level: 1 })).toContainText(/idioma/i);
    await expectNoOverflow(page, "landing 390px");
  });

  test("a landing segue o idioma da interface", async ({ page, context }) => {
    const baseURL = test.info().project.use.baseURL ?? "http://localhost:3000";
    await context.addCookies([{ name: "tt_locale", value: "en-US", url: baseURL }]);
    await page.goto("/");
    await expect(page.getByRole("heading", { level: 1 })).toContainText("naturally.");
    await expect(
      page.getByRole("link", { name: "Start for free" }).first(),
    ).toBeVisible();

    await page.goto("/privacy");
    await expect(page.getByRole("heading", { level: 1 })).toContainText("no fine print");
    await expectNoOverflow(page, "privacidade em inglês");
  });

  test("rota autenticada sem sessão volta para o login", async ({ page }) => {
    await page.goto("/app");
    await expect(page).toHaveURL(/\/login/);
    await expect(page.getByRole("heading", { name: "Bem-vindo de volta" })).toBeVisible();
  });
});

test.describe("fluxo autenticado", () => {
  test("login leva à home com dados reais", async ({ page }) => {
    const errors: string[] = [];
    page.on("pageerror", (error) => errors.push(error.message));

    await login(page);
    await expect(page.getByRole("link", { name: "Continuar lição" })).toBeVisible();
    await expect(page.locator("#main-content")).toContainText("Meta diária");
    await expectNoOverflow(page, "/app 1440px");
    expect(errors).toEqual([]);
  });

  test("as quatro telas de prática carregam sem erro", async ({ page }) => {
    const errors: string[] = [];
    page.on("pageerror", (error) => errors.push(error.message));
    await login(page);

    for (const [path, text] of [
      ["/fala", /Diga a frase|Habilidade concluída|Esta lição não tem exercícios|Você concluiu esta trilha/],
      ["/escuta", /Ouça e|Habilidade concluída|Esta lição não tem exercícios|Você concluiu esta trilha/],
      ["/escrita", /Escrita|Habilidade concluída|Esta lição não tem exercícios|Você concluiu esta trilha/],
    ] as const) {
      await page.goto(path);
      await expect(page.locator("#main-content")).toBeVisible();
      await expect(page.locator("#main-content")).toContainText(text);
      await expect(page.locator("#main-content")).not.toContainText("Não foi possível carregar");
      await expectNoOverflow(page, `${path} 1440px`);
    }

    await page.goto("/cartas");
    await expect(page.locator("#main-content")).toContainText(/Pense, fale|Nenhum baralho/);
    await expect(page.locator("#main-content")).not.toContainText("Não foi possível carregar");
    expect(errors).toEqual([]);
  });

  test("cartas mostra só a revisão de baralhos", async ({ page }) => {
    await login(page);
    await page.goto("/cartas");

    // Os exercícios de teste agora vivem no player da lição, não em /cartas.
    await expect(page.getByRole("button", { name: "Exercícios" })).toHaveCount(0);
    await expect(page.locator("#main-content")).not.toContainText("Não foi possível carregar");
  });
});
