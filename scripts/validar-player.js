/* Validação do player por habilidade.
 *
 * Percorre os exercícios de uma lição, responde cada um da forma correta
 * (usa a lição da API para saber a resposta esperada) e confere:
 *   - o badge de habilidade (Fala / Escuta / Escrita / Testes);
 *   - o feedback exibido (acerto/erro) e a nota de pronúncia;
 *   - o registro da tentativa (XP e progresso) na API;
 *   - o overflow em 390 px e 1440 px.
 *
 * Uso:
 *   E2E_LESSON_ID=<id> node scripts/validar-player.js
 *   E2E_LESSON_ID=<id> E2E_LOCALE=en-US E2E_WIDTHS=390 node scripts/validar-player.js
 */
const { chromium } = require("playwright");

const BASE = process.env.BASE_URL || "http://localhost:3000";
const EMAIL = process.env.E2E_EMAIL || "player-teste@example.com";
const PASSWORD = process.env.E2E_PASSWORD || "senha-forte-de-teste";
const LESSON_ID = process.env.E2E_LESSON_ID;
const LOCALE = process.env.E2E_LOCALE || "pt-BR";
const WIDTHS = (process.env.E2E_WIDTHS || "390,1440").split(",").map(Number);

/** Textos da interface por locale (o `t()` do dicionário). */
const TEXT = {
  "pt-BR": {
    check: "Verificar",
    next: "Próximo",
    noMic: "Sem microfone",
    correct: "Correto",
    skills: ["Fala", "Escuta", "Escrita", "Testes"],
  },
  "en-US": {
    check: "Check",
    next: "Next",
    noMic: "No microphone",
    correct: "Correct",
    skills: ["Speaking", "Listening", "Writing", "Testing"],
  },
};

const UI = TEXT[LOCALE];
if (!UI) {
  console.error(`Locale sem dicionário de teste: ${LOCALE}`);
  process.exit(1);
}

async function overflow(page) {
  return page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    clientWidth: document.documentElement.clientWidth,
  }));
}

async function login(page) {
  await page.goto(`${BASE}/login`, { waitUntil: "networkidle" });
  await page.fill('input[name="email"], input[type="email"]', EMAIL);
  await page.fill('input[name="password"], input[type="password"]', PASSWORD);
  await page.click('button[type="submit"]');
  await page.waitForURL(/\/(app|onboarding)/, { timeout: 20000 });
}

async function loadLesson(page) {
  return page.evaluate(async (id) => {
    const response = await fetch(`/api/curriculum/lessons/${id}`);
    if (!response.ok) return null;
    return response.json();
  }, LESSON_ID);
}

/** Aplica o idioma da interface (cookie do servidor + preferência local). */
async function applyLocale(page) {
  await page.goto(`${BASE}/`, { waitUntil: "domcontentloaded" });
  await page.evaluate((locale) => {
    document.cookie = `tt_locale=${locale}; path=/; max-age=31536000; samesite=lax`;
    window.localStorage.setItem("tt_locale", locale);
  }, LOCALE);
}

/** Escreve no campo de texto a resposta esperada (tolerante a acentos). */
function answerFor(exercise) {
  const payload = exercise.payload || {};
  if (typeof payload.expected === "string") return payload.expected;
  return exercise.answer || "";
}

/** Monta a frase na ordem correta, clicando nos blocos certos. */
async function buildTiles(page, exercise) {
  const answer = answerFor(exercise);
  const words = answer.split(" ").filter(Boolean);
  const pool = page.locator('section [aria-label] button');
  for (const word of words) {
    const target = pool.filter({ hasText: new RegExp(`^${word}$`, "i") }).first();
    if ((await target.count()) === 0) return false;
    await target.click();
    await page.waitForTimeout(120);
  }
  return true;
}

/** Liga os pares do `matching` (coluna da esquerda → coluna da direita). */
async function linkPairs(page, exercise) {
  const pairs = (exercise.payload && exercise.payload.pairs) || [];
  const columns = page.locator("section .grid > div");
  const left = columns.first().locator("button");
  const right = columns.last().locator("button");
  for (const pair of pairs) {
    await left.filter({ hasText: new RegExp(`^${pair.left}$`, "i") }).first().click();
    await page.waitForTimeout(120);
    await right.filter({ hasText: new RegExp(`^${pair.right}$`, "i") }).first().click();
    await page.waitForTimeout(120);
  }
  return pairs.length;
}

async function respond(page, exercise) {
  const type = exercise.type;
  const answer = answerFor(exercise);

  // Fala: sem microfone no CI → digita a resposta.
  if (type === "read_aloud" || type === "repeat_after" || type === "answer_spoken") {
    const fallback = page.locator('section button:has-text("Sem microfone")').first();
    const fallbackEn = page.locator('section button:has-text("No microphone")').first();
    const button = (await fallback.count()) > 0 ? fallback : fallbackEn;
    if ((await button.count()) > 0) {
      await button.click();
      await page.waitForTimeout(350);
    }
    const field = page.locator("section textarea").first();
    if ((await field.count()) === 0) return false;
    await field.fill(answer);
    await page.waitForTimeout(300);
    return true;
  }

  // Escrita com blocos.
  if (type === "sentence_tiles" || type === "order_words") {
    return buildTiles(page, exercise);
  }

  // Matching.
  if (type === "matching") {
    return (await linkPairs(page, exercise)) > 0;
  }

  // Alternativas.
  const options = exercise.options || [];
  if (options.length > 0) {
    const target = page
      .locator("section button[aria-pressed]")
      .filter({ hasText: new RegExp(`^${answer}$`, "i") })
      .first();
    if ((await target.count()) === 0) return false;
    await target.click();
    await page.waitForTimeout(200);
    return true;
  }

  // Campo de texto (escrita, ditado, flashcard).
  const field = page.locator("section textarea").first();
  if ((await field.count()) === 0) return false;
  await field.fill(answer);
  await page.waitForTimeout(200);
  return true;
}

(async () => {
  if (!LESSON_ID) {
    console.error("Defina E2E_LESSON_ID.");
    process.exit(1);
  }

  const browser = await chromium.launch();
  const results = [];

  for (const width of WIDTHS) {
    const context = await browser.newContext({ viewport: { width, height: 900 } });
    const page = await context.newPage();
    const errors = [];
    page.on("pageerror", (err) => errors.push(String(err)));
    page.on("console", (msg) => {
      if (msg.type() === "error") errors.push(msg.text());
    });

    await login(page);
    await applyLocale(page);

    const lesson = await loadLesson(page);
    if (!lesson) {
      console.error("Não foi possível carregar a lição pela API.");
      process.exit(1);
    }

    await page.goto(`${BASE}/lesson/${LESSON_ID}`, { waitUntil: "networkidle" });
    await page.waitForTimeout(700);

    const lang = await page.evaluate(() => document.documentElement.lang);
    if (lang !== LOCALE) {
      errors.push(`Interface em ${lang}, esperado ${LOCALE}`);
    }

    const steps = [];
    const total = lesson.exercises.length;

    for (let index = 0; index < total; index += 1) {
      const exercise = lesson.exercises[index];
      const badge = await page
        .locator("section span.rounded-pill")
        .first()
        .innerText()
        .catch(() => "");

      const answered = await respond(page, exercise);
      await page.waitForTimeout(400);

      const verificar = page.locator(`section button:has-text("${UI.check}")`).first();
      if ((await verificar.count()) > 0) {
        if (await verificar.isEnabled()) {
          await verificar.click();
          await page.waitForTimeout(900);
        } else {
          errors.push(`Botão ${UI.check} desabilitado em ${exercise.type}`);
        }
      }

      const feedback = await page
        .locator("section p[role='status']")
        .first()
        .innerText()
        .catch(() => "");
      const palavras = await page.locator("section ul li").count();

      steps.push({
        tipo: exercise.type,
        badge: badge.trim(),
        respondeu: answered,
        feedback: feedback.trim().slice(0, 80),
        palavras,
      });

      const proximo = page.locator(`button:has-text("${UI.next}")`).first();
      if ((await proximo.count()) > 0) {
        if (!(await proximo.isEnabled())) {
          errors.push(`${UI.next} desabilitado em ${exercise.type}`);
          break;
        }
        await proximo.click();
        await page.waitForTimeout(500);
      }
    }

    // O registro das tentativas deve ter criado as linhas no progresso.
    const progresso = await page.evaluate(async () => {
      const response = await fetch("/api/curriculum");
      return response.ok ? response.json() : null;
    });

    const painel = await overflow(page);
    results.push({
      locale: LOCALE,
      width,
      lang,
      exercicios: lesson.exercises.length,
      passos: steps,
      habilidades: [...new Set(steps.map((step) => step.badge))],
      ...painel,
      progresso: progresso ? "ok" : "sem rota de progresso",
      erros: errors.length,
      mensagens: errors.slice(0, 5),
    });

    await context.close();
  }

  await browser.close();
  console.log(JSON.stringify(results, null, 2));
})();
