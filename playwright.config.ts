import { defineConfig, devices } from "@playwright/test";

/**
 * E2E dos fluxos críticos da área autenticada.
 *
 * Requer o front em :3000 e a API + MySQL no ar (docker compose up).
 * O usuário padrão é criado por `scripts/seed-player-teste.py`; dá para
 * sobrescrever com E2E_EMAIL/E2E_PASSWORD.
 */
export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? "github" : "list",
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:3000",
    locale: "pt-BR",
    trace: "on-first-retry",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
});
