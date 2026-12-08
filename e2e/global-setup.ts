import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

/**
 * Prepara o usuário de teste antes da suíte.
 *
 * O seed recria a unidade `player-teste` e, por consequência, apaga as
 * tentativas antigas — sem isso, o player abriria na tela de conclusão e o
 * teste de lição não teria exercício novo para responder.
 *
 * Roda o script dentro do container da API (o banco só é acessível por lá).
 * Para usar um seed externo, defina `E2E_SEED=0`.
 */
export default async function globalSetup() {
  if (process.env.E2E_SEED === "0") return;

  const root = process.cwd();
  const script = readFileSync(resolve(root, "scripts/seed-player-teste.py"));

  try {
    const output = execFileSync(
      "docker",
      [
        "compose",
        "exec",
        "-T",
        "-e",
        "PYTHONPATH=/app",
        "-e",
        "SEED_API_URL=http://localhost:8000",
        "api",
        "python",
        "-",
      ],
      {
        cwd: root,
        input: script,
        encoding: "utf8",
        timeout: 120_000,
      },
    );
    const line = output
      .trim()
      .split("\n")
      .find((value) => value.startsWith("lição:"));
    console.log(`[e2e] seed do player-teste: ${line?.trim() ?? "ok"}`);
  } catch (error) {
    const detail = error instanceof Error ? error.message : String(error);
    throw new Error(
      "Não foi possível preparar o player-teste. Suba `docker compose up -d api` " +
        "ou rode `scripts/seed-player-teste.py` manualmente e use E2E_SEED=0. " +
        `Detalhe: ${detail}`,
    );
  }
}
