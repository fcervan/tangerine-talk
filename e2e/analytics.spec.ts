import { expect, test, type Page } from "@playwright/test";

/**
 * Consentimento de analytics: nada sem decisão, e a recusa é lembrada.
 * A coleta real usa `web-vitals` e é disparada só depois do aceite.
 */

const BANNER = /Preferência de analytics/;

async function consentValue(page: Page): Promise<string | null> {
  return page.evaluate(() => window.localStorage.getItem("tt_analytics_consent_v1"));
}

test.describe("analytics opt-in", () => {
  test("o banner aparece e a recusa é lembrada ao recarregar", async ({ page }) => {
    await page.goto("/");
    const banner = page.getByRole("region", { name: BANNER });
    await expect(banner).toBeVisible();

    await banner.getByRole("button", { name: "Agora não" }).click();
    await expect(banner).toBeHidden();
    expect(await consentValue(page)).toBe("denied");

    await page.reload();
    await expect(page.getByRole("region", { name: BANNER })).toBeHidden();
    expect(await consentValue(page)).toBe("denied");
  });

  test("o aceite libera a medição e a preferência pode ser revista", async ({ page }) => {
    await page.goto("/");
    const banner = page.getByRole("region", { name: BANNER });
    await banner.getByRole("button", { name: "Aceitar medição" }).click();
    expect(await consentValue(page)).toBe("granted");

    await page.reload();
    await expect(page.getByRole("region", { name: BANNER })).toBeHidden();

    // A página de privacidade mostra o estado e permite voltar ao banner.
    await page.goto("/privacy");
    await expect(page.getByRole("heading", { level: 1 })).toContainText(
      "Seus dados",
    );
    await expect(page.getByText(/Medição de performance:/)).toContainText("aceita");

    await page.getByRole("button", { name: "Revisar preferência" }).click();
    await expect(page.getByRole("region", { name: BANNER })).toBeVisible();
    expect(await consentValue(page)).toBeNull();
  });
});
