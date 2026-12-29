import { expect, test, type Page } from "@playwright/test";

import { login } from "./helpers";

/**
 * Fluxo de lição pela tela de Escuta: responder, ganhar XP e concluir a
 * trilha da habilidade. Usa a pontuação determinística (`/tutor/score/text`),
 * então não precisa de provedor de IA nem de áudio.
 *
 * Depende do seed (`e2e/global-setup.ts`): sem ele o usuário abriria na tela
 * de conclusão em vez de um exercício novo.
 */

interface SessionExercise {
  prompt: string;
  answer: string;
  options: string[] | null;
}

interface SkillSessionBody {
  position: number;
  completed?: boolean;
  skill_done?: boolean;
  exercises: SessionExercise[];
}

async function listeningSession(page: Page): Promise<SkillSessionBody> {
  const response = await page.request.get("/api/me/session?skill=listening");
  expect(response.ok()).toBeTruthy();
  return (await response.json()) as SkillSessionBody;
}

async function dailyXp(page: Page): Promise<number> {
  const response = await page.request.get("/api/me/dashboard");
  expect(response.ok()).toBeTruthy();
  const dashboard = (await response.json()) as { xp: { today: number } };
  return dashboard.xp.today;
}

test.describe("lição", () => {
  test("a trilha de escuta registra tentativas, dá XP e conclui", async ({ page }) => {
    test.setTimeout(90_000);
    await login(page);

    const before = await listeningSession(page);
    expect(
      before.completed,
      "o seed não rodou: rode `E2E_SEED=1 npx playwright test` ou o seed manual",
    ).toBeFalsy();
    expect(before.position).toBe(1);
    expect(before.exercises.length).toBeGreaterThan(0);

    const xpBefore = await dailyXp(page);

    await page.goto("/escuta");
    await expect(page.getByRole("heading", { level: 1 })).toContainText("Ouça e responda");

    for (const [index, exercise] of before.exercises.entries()) {
      // O enunciado do exercício atual é um h2 com foco automático.
      await expect(page.getByRole("heading", { level: 2 })).toHaveText(exercise.prompt);

      if (exercise.options && exercise.options.length > 0) {
        await page
          .getByRole("button", { name: exercise.answer, exact: true })
          .click();
      } else {
        await expect(
          page.getByRole("button", { name: "Ver Transcrição" }),
        ).toHaveCount(0);
        await page.getByLabel("Sua resposta").fill(exercise.answer);
        await page.getByRole("button", { name: "Verificar" }).click();
        // No ditado, a transcrição fica disponível só depois de verificar.
        await page.getByRole("button", { name: "Ver Transcrição" }).click();
        await expect(
          page.getByText(`Transcrição: ${exercise.answer}`),
        ).toBeVisible();
      }

      await expect(page.getByText(/Isso mesmo! \+10 XP/)).toBeVisible();
      await page.getByRole("button", { name: "Continuar" }).click();

      if (index + 1 < before.exercises.length) {
        // O próximo exercício precisa entrar antes do próximo passo do laço.
        await expect(page.getByRole("heading", { level: 2 })).not.toHaveText(
          exercise.prompt,
        );
      }
    }

    // Terminada a escuta da lição atual, a fila fica na mesma lição e
    // sinaliza que a habilidade acabou (a trilha inteira não acabou).
    await expect(page.getByText("Habilidade concluída nesta lição.")).toBeVisible();
    await expect(page.getByRole("link", { name: "Abrir a lição" })).toBeVisible();

    const after = await listeningSession(page);
    expect(after.skill_done).toBe(true);

    const xpAfter = await dailyXp(page);
    expect(xpAfter - xpBefore).toBeGreaterThanOrEqual(10 * before.exercises.length);

    // O estado continua valendo ao recarregar a tela (persistiu no banco).
    await page.reload();
    await expect(page.getByText("Habilidade concluída nesta lição.")).toBeVisible();

    // E a trilha completa mostra o XP novo.
    await page.getByRole("link", { name: "Ver na trilha" }).click();
    await expect(page).toHaveURL(/\/sua-trilha$/);
    const dashboardXp = await dailyXp(page);
    expect(dashboardXp).toBe(xpAfter);
  });
});
