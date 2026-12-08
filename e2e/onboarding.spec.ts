import { expect, test, type Page } from "@playwright/test";

import { disableAnalytics } from "./helpers";

/**
 * Onboarding com conta nova, sem depender de provedor de IA.
 *
 * O passo de inferência usa o Ollama Local: é o único provedor `text` sem
 * chave. O programa gerado fica na fila e pode falhar (não há Ollama rodando);
 * o teste valida o que o onboarding promete — salvar a configuração e entrar
 * no app. A conta é apagada no fim para não acumular lixo no MySQL.
 */

const PASSWORD = "senha-forte-de-teste";

async function deleteAccount(page: Page, password: string) {
  try {
    await page.request.delete("/api/me", { data: { password } });
  } catch {
    // A conta pode não ter sido criada (falha antes do cadastro): nada a limpar.
  }
}

test.describe("onboarding", () => {
  test("cadastro público percorre o wizard e persiste as escolhas", async ({ page }) => {
    test.setTimeout(60_000);
    const email = `e2e-onboarding-${Date.now()}@example.com`;

    try {
      await disableAnalytics(page);
      await page.goto("/cadastro");
      await page.getByLabel("Nome").fill("E2E Onboarding");
      await page.getByLabel("E-mail").fill(email);
      await page.getByLabel("Senha").fill(PASSWORD);
      await page.getByRole("button", { name: "Criar conta" }).click();

      await expect(page).toHaveURL(/\/onboarding$/);

      // 1) Idioma da interface
      await expect(
        page.getByRole("heading", { level: 1, name: "Idioma da interface" }),
      ).toBeVisible();
      await page.getByRole("button", { name: "Português (BR)" }).click();
      await page.getByRole("button", { name: "Continuar" }).click();

      // 2) Idiomas a estudar
      await expect(page.getByRole("heading", { level: 1, name: "Idiomas a estudar" })).toBeVisible();
      await page.getByRole("button", { name: "Espanhol", exact: true }).click();
      await page.getByRole("button", { name: "Continuar" }).click();

      // 3) Provedores: Ollama Local não exige chave.
      await expect(
        page.getByRole("heading", { level: 1, name: "Provedores e modelos" }),
      ).toBeVisible();
      const textProvider = page.locator("#provider-text-0");
      await expect(textProvider).toBeVisible();
      await textProvider.click();
      await page.getByRole("option", { name: "Ollama Local" }).click();
      await page.getByRole("button", { name: "Continuar" }).click();

      // 4) Nível
      await expect(page.getByRole("heading", { level: 1, name: "Seu nível" })).toBeVisible();
      await page.getByRole("button", { name: "A1 · Iniciante" }).click();
      await page.getByRole("button", { name: "Continuar" }).click();

      // 5) Base do programa (padrão: programa padrão, sem currículo)
      await expect(page.getByRole("heading", { level: 1, name: "Base do programa" })).toBeVisible();
      await page.getByRole("button", { name: "Continuar" }).click();

      // 6) Meta diária e resumo
      await expect(page.getByRole("heading", { level: 1, name: "Meta diária" })).toBeVisible();
      await page.getByLabel("Meta diária").fill("20");
      await page.getByRole("button", { name: "Começar a estudar" }).click();

      await expect(page).toHaveURL(/\/app$/);
      await expect(page.locator("#main-content")).toContainText("Meta diária");

      const me = (await (await page.request.get("/api/me")).json()) as {
        onboarding_completed: boolean;
        ui_language: string;
        study_languages: string[];
        target_language: string | null;
        level: string | null;
        settings: Record<string, unknown>;
      };
      expect(me.onboarding_completed).toBe(true);
      expect(me.ui_language).toBe("pt-BR");
      expect(me.study_languages).toEqual(["es-ES"]);
      expect(me.target_language).toBe("es-ES");
      expect(me.level).toBe("A1");
      expect(me.settings.daily_goal_minutes).toBe(20);
    } finally {
      await deleteAccount(page, PASSWORD);
    }
  });
});
