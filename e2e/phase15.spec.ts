import { expect, test } from "@playwright/test";

import { login } from "./helpers";

/** Fase 15: certificados e verificação pública. */
test.describe("certificados", () => {
  test("a página de certificados abre e a verificação pública responde", async ({
    page,
  }) => {
    await login(page);
    await page.goto("/certificado");
    await expect(page.getByRole("heading", { name: "Seus certificados" })).toBeVisible();
    await expect(page.getByText("Prontos para emitir")).toBeVisible();

    await page.goto("/verificar/CODIGO-INEXISTENTE");
    await expect(
      page.getByText("Certificado não encontrado."),
    ).toBeVisible();
  });
});
