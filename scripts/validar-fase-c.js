/* Validação da Fase C no browser: tela de provedores (papel imagem) e
   player de lição com exercício de imagem. Confere overflow em 390/1440. */
const { chromium } = require("playwright");

const BASE = process.env.BASE_URL || "http://localhost:3000";
const EMAIL = process.env.E2E_EMAIL || "e2e-imagem@example.com";
const PASSWORD = process.env.E2E_PASSWORD || "senha-forte-de-teste";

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

(async () => {
  const browser = await chromium.launch();
  const results = [];

  for (const width of [390, 1440]) {
    const context = await browser.newContext({ viewport: { width, height: 900 } });
    const page = await context.newPage();
    const errors = [];
    page.on("pageerror", (err) => errors.push(String(err)));
    page.on("console", (msg) => {
      if (msg.type() === "error") errors.push(msg.text());
    });

    await login(page);

    // 1. Tela de provedores: o papel Imagem existe
    await page.goto(`${BASE}/providers`, { waitUntil: "networkidle" });
    await page.waitForTimeout(900);
    const roles = await page.locator("section h3").allInnerTexts();
    const hasImage = roles.some((text) => /imagem|image/i.test(text));
    const costWarning = await page.locator("text=/custa dinheiro|costs money/i").count();
    const providersPanel = await overflow(page);
    results.push({
      width,
      tela: "providers",
      papeis: roles,
      temPapelImagem: hasImage,
      avisoCusto: costWarning,
      ...providersPanel,
      erros: errors.length,
    });

    // 1b. Papel Imagem: adicionar provedor sugere o modelo do catálogo
    const secao = page
      .locator("h3", { hasText: "Imagem" })
      .first()
      .locator("xpath=ancestor::section[1]");
    let modeloSugerido = null;
    if ((await secao.count()) > 0) {
      await secao.scrollIntoViewIfNeeded();
      await secao.locator('button:has-text("Adicionar provedor")').first().click();
      await page.waitForTimeout(400);
      const combo = secao.locator("[aria-haspopup='listbox']").first();
      await combo.click();
      await page.waitForTimeout(300);
      await page.getByRole("option", { name: /OpenAI/ }).first().click();
      await page.waitForTimeout(500);
      const modelo = secao.locator('input[id^="model-image-"]').first();
      modeloSugerido = await modelo.inputValue();
      const painelImagem = await overflow(page);
      results.push({
        width,
        tela: "providers-imagem",
        modeloSugerido,
        ...painelImagem,
        erros: errors.length,
      });
    }

    // 2. Trilha
    await page.goto(`${BASE}/curriculum`, { waitUntil: "networkidle" });
    await page.waitForTimeout(900);
    const curriculumPanel = await overflow(page);
    results.push({ width, tela: "curriculum", ...curriculumPanel, erros: errors.length });

    // 3. Player: acha pela API a lição com exercício de imagem e abre
    const alvo = await page.evaluate(async () => {
      const resposta = await fetch("/api/curriculum?target_language=es");
      const dados = await resposta.json();
      for (const unidade of dados.units || []) {
        for (const licao of unidade.lessons || []) {
          const detalhe = await fetch(`/api/curriculum/lessons/${licao.id}`);
          if (!detalhe.ok) continue;
          const json = await detalhe.json();
          const exercicio = (json.exercises || []).find(
            (item) => item.type === "image_naming",
          );
          if (exercicio) {
            return {
              id: licao.id,
              titulo: json.title,
              imageUrl: exercicio.image_url,
              disponivel: exercicio.image_available,
            };
          }
        }
      }
      return null;
    });

    let lessonInfo = { alvo: null };
    if (alvo) {
      await page.goto(`${BASE}/lesson/${alvo.id}`, { waitUntil: "networkidle" });
      await page.waitForTimeout(900);
      for (let i = 0; i < 12; i += 1) {
        if ((await page.locator("section img").count()) > 0) break;
        const next = page.locator('button:has-text("Próximo")');
        if ((await next.count()) > 0) {
          await next.first().click();
          await page.waitForTimeout(450);
        } else {
          break;
        }
      }
      const img = page.locator("section img").first();
      const src = (await img.count()) > 0 ? await img.getAttribute("src") : null;
      const natural = src
        ? await page.evaluate((url) => {
            const el = document.querySelector("section img");
            return el ? { w: el.naturalWidth, h: el.naturalHeight } : null;
          }, src)
        : null;
      const texto = await page.locator("section").first().innerText().catch(() => "");
      lessonInfo = {
        alvo,
        src,
        natural,
        texto: texto.replace(/\n/g, " | ").slice(0, 160),
      };
    }
    const lessonPanel = await overflow(page);
    results.push({
      width,
      tela: "lesson",
      achouExercicioImagem: Boolean(alvo),
      ...lessonInfo,
      ...lessonPanel,
      erros: errors.length,
      mensagens: errors.slice(0, 3),
    });

    await context.close();
  }

  await browser.close();
  console.log(JSON.stringify(results, null, 2));
})();
