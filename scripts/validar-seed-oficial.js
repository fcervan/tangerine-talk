/* Validação do conteúdo oficial no player — enunciados bilíngues.
 *
 * Diferente de `validar-player.js` (lição de teste com os 14 tipos), aqui o
 * alvo é o seed oficial: o enunciado de `flashcard`, `multiple_choice` e
 * `translation` deve ser montado no idioma da interface, sem sobrar o texto
 * literal em pt-BR quando a interface está em en-US.
 *
 * Confere também:
 *   - "Mostrar a resposta" só no flashcard (não vaza a resposta);
 *   - resposta certa → feedback de acerto;
 *   - overflow em 390 px e 1440 px;
 *   - zero erro de console.
 *
 * Uso:
 *   node scripts/validar-seed-oficial.js
 *   E2E_LOCALE=en-US E2E_WIDTHS=390 node scripts/validar-seed-oficial.js
 *   E2E_LESSON_ID=<id> node scripts/validar-seed-oficial.js
 */
const { chromium } = require("playwright");

const BASE = process.env.BASE_URL || "http://localhost:3000";
const EMAIL = process.env.E2E_EMAIL || "player-teste@example.com";
const PASSWORD = process.env.E2E_PASSWORD || "senha-forte-de-teste";
const TARGET = process.env.E2E_TARGET || "es";
const LOCALE = process.env.E2E_LOCALE || "pt-BR";
const LESSON_ID = process.env.E2E_LESSON_ID || null;
const WIDTHS = (process.env.E2E_WIDTHS || "390,1440").split(",").map(Number);

const UI = {
  "pt-BR": {
    correct: /Correto/i,
    check: "Verificar",
    next: "Próximo",
    showAnswer: "Mostrar a resposta",
    instructions: {
      flashcard: /^O que significa/,
      multiple_choice: /^Como se diz/,
      translation: /^Traduza para/,
    },
    estrangeiro: /What does|How do you say|Translate into/,
  },
  "en-US": {
    correct: /Correct/i,
    check: "Check",
    next: "Next",
    showAnswer: "Show the answer",
    instructions: {
      flashcard: /^What does/,
      multiple_choice: /^How do you say/,
      translation: /^Translate into/,
    },
    estrangeiro: /O que significa|Como se diz|Traduza para/,
  },
}[LOCALE];

if (!UI) {
  console.error(`Locale sem dicionário de teste: ${LOCALE}`);
  process.exit(1);
}

const LOCALIZED = new Set(["flashcard", "multiple_choice", "translation"]);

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

/** O backend resolve a glosa pelo `ui_language`: sincroniza a preferência. */
async function applyLocale(page) {
  await page.evaluate(async (locale) => {
    document.cookie = `tt_locale=${locale}; path=/; max-age=31536000; samesite=lax`;
    window.localStorage.setItem("tt_locale", locale);
    await fetch("/api/me", {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ui_language: locale }),
    });
  }, LOCALE);
}

async function discoverLesson(page) {
  return page.evaluate(async (target) => {
    const response = await fetch(`/api/curriculum?target_language=${target}`);
    if (!response.ok) return null;
    const data = await response.json();
    const unit = (data.units || []).find((entry) => entry.lessons.length > 0);
    return unit ? unit.lessons[0].id : null;
  }, TARGET);
}

async function loadLesson(page, id) {
  return page.evaluate(async (lessonId) => {
    const response = await fetch(`/api/curriculum/lessons/${lessonId}`);
    return response.ok ? response.json() : null;
  }, id);
}

function answerFor(exercise) {
  const payload = exercise.payload || {};
  if (typeof payload.expected === "string") return payload.expected;
  return exercise.answer || "";
}

async function answer(page, exercise) {
  const expected = answerFor(exercise);
  const options = exercise.options || [];
  if (options.length > 0) {
    const target = page
      .locator("section button[aria-pressed]")
      .filter({ hasText: new RegExp(`^${expected}$`, "i") })
      .first();
    if ((await target.count()) === 0) return false;
    await target.click();
    await page.waitForTimeout(200);
    return true;
  }
  const field = page.locator("section textarea").first();
  if ((await field.count()) === 0) return false;
  await field.fill(expected);
  await page.waitForTimeout(200);
  return true;
}

(async () => {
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

    const lessonId = LESSON_ID || (await discoverLesson(page));
    if (!lessonId) {
      console.error("Não foi possível descobrir uma lição do conteúdo oficial.");
      process.exit(1);
    }

    const lesson = await loadLesson(page, lessonId);
    if (!lesson) {
      console.error("Não foi possível carregar a lição pela API.");
      process.exit(1);
    }

    await page.goto(`${BASE}/lesson/${lessonId}`, { waitUntil: "networkidle" });
    await page.waitForTimeout(700);

    const lang = await page.evaluate(() => document.documentElement.lang);
    if (lang !== LOCALE) errors.push(`Interface em ${lang}, esperado ${LOCALE}`);

    const steps = [];
    for (const exercise of lesson.exercises) {
      const instruction = (
        await page.locator("section p.text-lg").first().innerText().catch(() => "")
      ).trim();

      if (LOCALIZED.has(exercise.type)) {
        const pattern = UI.instructions[exercise.type];
        if (!pattern.test(instruction)) {
          errors.push(`${exercise.type}: enunciado fora do padrão — "${instruction}"`);
        }
        if (UI.estrangeiro.test(instruction)) {
          errors.push(`${exercise.type}: texto de outro idioma — "${instruction}"`);
        }
      }

      // "Mostrar a resposta" não pode existir fora do flashcard.
      const reveal = page.locator(`section button:has-text("${UI.showAnswer}")`);
      const revealCount = await reveal.count();
      if (exercise.type === "flashcard" && revealCount === 0) {
        errors.push("flashcard sem botão de mostrar a resposta");
      }
      if (exercise.type !== "flashcard" && revealCount > 0) {
        errors.push(`${exercise.type}: vazou o botão de mostrar a resposta`);
      }

      const answered = await answer(page, exercise);
      if (!answered) errors.push(`${exercise.type}: não foi possível responder`);

      const check = page.locator(`section button:has-text("${UI.check}")`).first();
      if ((await check.count()) > 0 && (await check.isEnabled())) {
        await check.click();
        await page.waitForTimeout(900);
      }

      const feedback = (
        await page.locator("section p[role='status']").first().innerText().catch(() => "")
      ).trim();
      if (!UI.correct.test(feedback)) {
        errors.push(`${exercise.type}: feedback sem acerto — "${feedback.slice(0, 80)}"`);
      }

      steps.push({ type: exercise.type, skill: exercise.skill, instruction, feedback: feedback.slice(0, 60) });

      const next = page.locator(`button:has-text("${UI.next}")`).first();
      if ((await next.count()) > 0) {
        if (!(await next.isEnabled())) {
          errors.push(`${UI.next} desabilitado em ${exercise.type}`);
          break;
        }
        await next.click();
        await page.waitForTimeout(400);
      }
    }

    const panel = await overflow(page);
    results.push({
      locale: LOCALE,
      width,
      lesson: lesson.slug,
      target_language: lesson.target_language,
      lang,
      ...panel,
      overflow: panel.scrollWidth > panel.clientWidth,
      steps,
      erros: errors.length,
      mensagens: errors.slice(0, 8),
    });

    await context.close();
  }

  // Devolve o usuário de teste ao pt-BR para não afetar outras validações.
  if (LOCALE !== "pt-BR") {
    const context = await browser.newContext();
    const page = await context.newPage();
    await login(page);
    await page.evaluate(async () => {
      document.cookie = "tt_locale=pt-BR; path=/; max-age=31536000; samesite=lax";
      window.localStorage.setItem("tt_locale", "pt-BR");
      await fetch("/api/me", {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ui_language: "pt-BR" }),
      });
    });
    await context.close();
  }

  await browser.close();
  console.log(JSON.stringify(results, null, 2));
  const failed = results.some((entry) => entry.erros > 0 || entry.overflow);
  process.exit(failed ? 1 : 0);
})();
