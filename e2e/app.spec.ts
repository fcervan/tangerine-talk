import { expect, test, type Page } from "@playwright/test";

const EMAIL = process.env.E2E_EMAIL ?? "player-teste@example.com";
const PASSWORD = process.env.E2E_PASSWORD ?? "senha-forte-de-teste";

async function login(page: Page) {
  await page.goto("/login");
  await page.getByLabel("E-mail").fill(EMAIL);
  await page.getByLabel("Senha").fill(PASSWORD);
  await page.getByRole("button", { name: "Entrar" }).click();
  await expect(page).toHaveURL(/\/app$/);
}

async function expectNoOverflow(page: Page, label: string) {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow, `${label} estourou ${overflow}px na horizontal`).toBeLessThanOrEqual(0);
}

test.describe("fluxo público", () => {
  test("a landing carrega em 390px sem overflow", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 900 });
    await page.goto("/");
    await expect(page.getByRole("heading", { level: 1 })).toContainText(/idioma/i);
    await expectNoOverflow(page, "landing 390px");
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
      ["/fala", /Diga a frase|Você concluiu esta trilha/],
      ["/escuta", /Ouça e|Você concluiu esta trilha/],
      ["/escrita", /Escrita|Você concluiu esta trilha/],
    ] as const) {
      await page.goto(path);
      await expect(page.locator("#main-content")).toBeVisible();
      await expect(page.locator("#main-content")).toContainText(text);
      await expect(page.locator("#main-content")).not.toContainText("Não foi possível carregar");
      await expectNoOverflow(page, `${path} 1440px`);
    }

    await page.goto("/cartas");
    await expect(page.getByRole("button", { name: "Exercícios" })).toBeVisible();
    await expect(page.locator("#main-content")).not.toContainText("Não foi possível carregar");
    expect(errors).toEqual([]);
  });

  test("as abas de cartas alternam sem perder a tela", async ({ page }) => {
    await login(page);
    await page.goto("/cartas");

    const exercises = page.getByRole("button", { name: "Exercícios" });
    const review = page.getByRole("button", { name: "Revisão de cartas" });
    await expect(exercises).toHaveAttribute("aria-pressed", "true");

    await review.click();
    await expect(review).toHaveAttribute("aria-pressed", "true");
    await expect(exercises).toHaveAttribute("aria-pressed", "false");

    await exercises.click();
    await expect(exercises).toHaveAttribute("aria-pressed", "true");
    await expect(page.locator("#main-content")).not.toContainText("Não foi possível carregar");
  });
});
