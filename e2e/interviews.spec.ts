import { expect, test, type Page } from "@playwright/test";

import { expectNoOverflow, login } from "./helpers";

/**
 * Entrevistas com IA: lobby, etapa guiada por digitação usando o streaming
 * SSE (`/turn/stream`), relatório e modo contínuo (mãos livres).
 *
 * O usuário do seed estuda espanhol, então as falas da etapa 0 seguem o
 * roteiro determinístico de `api/app/interviews/scripts.py` e não dependem
 * de provedor de LLM nem de áudio.
 */

interface StartedInterview {
  session: { id: string };
}

async function deleteInterview(page: Page, id: string): Promise<void> {
  await page.request.delete(`/api/interviews/${id}`);
}

async function startStageZero(page: Page, options: { video?: boolean } = {}): Promise<string> {
  const videoToggle = page.getByRole("checkbox", { name: /Gravar em vídeo/ });
  if (options.video === false) await videoToggle.uncheck();
  const card = page.locator("article").filter({ hasText: "Primeiras palavras" });
  const started = page.waitForResponse(
    (response) =>
      response.url().endsWith("/api/interviews") &&
      response.request().method() === "POST",
  );
  await card.getByRole("button", { name: "Iniciar entrevista" }).click();
  const response = await started;
  expect(response.status()).toBe(201);
  const body = (await response.json()) as StartedInterview;
  await expect(page.getByRole("heading", { name: "Primeiras palavras", level: 1 })).toBeVisible();
  return body.session.id;
}

test.describe("entrevistas com IA", () => {
  test("etapa guiada completa com streaming SSE e gera relatório", async ({ page }) => {
    test.setTimeout(90_000);
    await login(page);
    await page.goto("/entrevistas");
    await expect(
      page.getByRole("heading", { name: "Treine entrevistas de verdade" }),
    ).toBeVisible();
    await expect(page.getByRole("tab", { name: "Entrevistas" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    await expect(page.getByRole("tab", { name: "Vídeos" })).toBeVisible();
    await expectNoOverflow(page, "lobby de entrevistas");

    const sessionId = await startStageZero(page, { video: false });
    try {
      const interviewer = page.locator('section[aria-label="Entrevistadora"]');
      await expect(interviewer).toContainText("¡Buenos días! Bienvenido.");

      await page.getByRole("button", { name: "Prefiro digitar" }).click();
      const input = page.getByLabel("Digite sua resposta no idioma estudado...");
      const send = page.getByRole("button", { name: "Enviar", exact: true });

      const turns: Array<[string, string | null]> = [
        ["hola", "¿Cómo estás?"],
        ["Estoy bien, gracias.", "¿Cómo te llamas?"],
        ["Me llamo Ana.", "¡Gracias! ¡Adiós, hasta pronto!"],
        // A última resposta encerra a entrevista e já abre o relatório.
        ["adiós, hasta luego", null],
      ];

      for (const [answer, expected] of turns) {
        // Cada resposta do turno passa pelo endpoint SSE uma única vez.
        const streaming = page.waitForResponse(
          (response) =>
            response.url().includes(`/interviews/${sessionId}/turn/stream`) &&
            response.request().method() === "POST",
        );
        await input.fill(answer);
        await send.click();
        const response = await streaming;
        expect(response.status()).toBe(200);
        expect(response.headers()["content-type"]).toContain("text/event-stream");
        if (expected) await expect(interviewer).toContainText(expected);
      }

      await expect(
        page.getByRole("heading", { name: "Entrevista concluída" }),
      ).toBeVisible();
      await expect(page.getByText("Participação")).toBeVisible();
      await expect(page.getByText("Compreensão")).toBeVisible();
      await expect(page.getByText("Estoy bien, gracias.").first()).toBeVisible();
      await expect(page.getByText("¡Fue un placer hablar contigo!").first()).toBeVisible();

      // O relatório ficou salvo na história (aparece no lobby).
      await page.getByRole("button", { name: "Voltar" }).click();
      await expect(page.getByRole("heading", { name: "Suas entrevistas" })).toBeVisible();
      await expect(page.getByText(/Concluída/).first()).toBeVisible();
    } finally {
      await deleteInterview(page, sessionId);
    }
  });

  test("modo contínuo (mãos livres) aparece na chamada e encerra sem respostas", async ({
    page,
  }) => {
    test.setTimeout(60_000);
    await login(page);
    await page.goto("/entrevistas");

    const sessionId = await startStageZero(page, { video: false });
    try {
      const handsFree = page.getByRole("checkbox", { name: "Mãos livres (contínuo)" });
      await expect(handsFree).not.toBeChecked();
      await handsFree.check();
      await expect(
        page.getByText(
          "A entrevistadora fala, você responde e a conversa segue sozinha. Fale por cima para interromper.",
        ),
      ).toBeVisible();
      await expectNoOverflow(page, "chamada da entrevista");

      // Encerrar no meio guarda a sessão como abandonada (sem respostas).
      await page.getByRole("button", { name: "Encerrar", exact: true }).click();
      await page.getByRole("button", { name: "Sim, encerrar" }).click();
      await expect(
        page.getByRole("heading", { name: "Entrevista concluída" }),
      ).toBeVisible();
      await expect(
        page.getByText("Esta entrevista foi encerrada sem respostas."),
      ).toBeVisible();
    } finally {
      await deleteInterview(page, sessionId);
    }
  });
});
