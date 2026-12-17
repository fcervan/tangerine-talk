# AGENTS.md — Tangerine Talk

> Contexto para agentes de código (OpenCode e outros) que forem continuar este projeto.
> **Idioma de trabalho: português do Brasil.** Responda sempre em pt-BR.
> Todos os caminhos aqui são **relativos à raiz do projeto** — ele pode ser movido de pasta sem quebrar nada.

---

## 1. O que é este projeto

Tutor de idiomas com IA **gratuito, open source (MIT) e auto-hospedável**. A landing
está pronta (copy nos dicionários `landing.*`, pt-BR/en-US) e o backend já tem identidade e multiusuário.

**Fase atual:** Fases 1–15 concluídas (a Fase 14 fecha o Web Push real), com a **área autenticada
redesenhada** no padrão do protótipo (home `/app` + `/fala`, `/escuta`, `/escrita`
e `/cartas`, liga real, meta em XP e seed com exercícios derivados das 4
habilidades). FastAPI, MySQL, migração, login por cookie
`httpOnly`, refresh rotacionado, convites, papéis `owner`/`member`, perfil, exportação
e exclusão de conta; **BYOK** com chave por usuário cifrada (Fernet), teste de conexão,
cadeia de fallback e modo offline; **conteúdo versionado** com trilha, lições,
exercícios, glossas por `ui_language`, decks oficiais e progresso por usuário;
**tutor de IA** com chat, correção, TTS/STT, player de lição com 4 habilidades e
fallback automático entre provedores; **gamificação** com XP, streak, SRS (SM-2),
selos, ligas semanais e missões diárias; **Qdrant** com cliente, embedding
híbrido (BGE-M3, denso+esparso), worker do outbox, busca híbrida, grounding no
tutor e reindex blue/green (Fase 11); **rota por papel**
(`provider_routes`: texto/STT/TTS/imagem) e **motor de voz local** (Kokoro/ONNX,
sem chave, modelo em volume); **geração de programas** com worker em background,
reparo determinístico do conteúdo gerado e painel de progresso; **player por
habilidade** (fala, escuta, escrita, testes) com pontuação determinística
(sem LLM), progresso por tentativa e missões por habilidade; **enunciado do
player bilíngue** (instrução montada no front a partir da glosa, `translation`
como Escrita e "mostrar a resposta" só no flashcard).
287 testes passam (incluindo isolamento entre usuários).
**Performance (Fase 9):** landing em 165 kB de First Load JS com GSAP/Lenis sob
demanda, Web Vitals com opt-in (sem dados pessoais), copy da landing em
`landing.*` (pt-BR/en-US) e 11 testes E2E.
**Próximas fases:** TTS/STT dedicado, cenários, notificações e certificados.
Ver seção 10.

---

## 2. Stack e versões

Versões **instaladas** (verificadas em `node_modules`):

| Camada | Tecnologia | Versão |
|---|---|---|
| Framework | Next.js (App Router) | 14.2.15 |
| UI | React / React DOM | 18.3.1 |
| Linguagem | TypeScript (strict) | 5.9.3 |
| Estilo | Tailwind CSS (v3) | 3.4.19 |
| Animações de UI | Framer Motion | 11.18.2 |
| Animações de scroll | GSAP + ScrollTrigger | 3.15.1 |
| Scroll suave | Lenis | 1.3.27 |
| Build | PostCSS / Autoprefixer | 8.5.32 / 10.6.2 |

Ambiente usado: Node v20.18.2, npm 10.8.2.

**Não há:** ESLint, Prettier, Jest/Vitest, Tailwind plugins, biblioteca de estado, i18n. O Playwright entra só como runner E2E (`npx playwright test`), fora do bundle.

---

## 3. Comandos

```bash
npm install        # instalar dependências
npm run dev        # dev server em http://localhost:3000
npm run build      # build de produção
npm start          # servir o build

npx tsc --noEmit                              # front

cd api
uv sync                                        # instala o backend
uv run pytest -q                               # 287 testes
uv run ruff check . && uv run mypy app
uv run alembic upgrade head                    # aplica migrações no MySQL
uv run python -m app.cli create-owner --help   # bootstrap do owner
```

```bash
npx playwright test      # E2E: front :3000 + API :8010 + seed automático
E2E_SEED=0 npx playwright test   # usa um seed feito à mão
```

### ⚠️ Armadilha crítica: `build` e `dev` ao mesmo tempo

**Nunca rode `npm run build` com o `npm run dev` ativo no mesmo diretório.** Os dois compartilham `.next`; o build apaga o CSS do dev e o site passa a carregar **sem estilo** (o HTML pede `/_next/static/css/app/layout.css` e recebe **404**). Isso já aconteceu neste projeto e pareceu "layout quebrado".

Se acontecer:

```bash
# 1. pare o dev server
# 2. remova o .next contaminado
rm -rf .next
# 3. suba o dev novamente
npm run dev
# 4. no navegador: Ctrl+Shift+R
```

Para testar produção, pare o dev antes (ou use outra worktree/cópia).

### Retomando o projeto em outro path

```bash
# 1. copie a pasta (node_modules e .next podem ficar de fora)
rsync -a --exclude node_modules --exclude .next tangerine-talk/ /novo/caminho/

# 2. instale e suba
cd /novo/caminho
npm install
npm run dev
```

- **Nenhum caminho absoluto está no código**: o alias `@/*` e o `paths` do `tsconfig.json` são relativos à raiz. Mover a pasta não quebra imports.
- `.next/` é regenerado no primeiro `dev` ou `build`.
- Se for para **outra máquina**, copie também `package-lock.json` (garante as mesmas versões) e o arquivo de referência citado na seção 12.
- Se a sessão do agente for nova, ele deve ler este `AGENTS.md` antes de qualquer alteração.

---

## 4. Estrutura

```
app/
  layout.tsx            # locale do cookie, metadata i18n, Poppins, globals.css
  (marketing)/page.tsx  # landing (LenisProvider > Navbar > sections > Footer)
  (marketing)/privacy/  # política de privacidade + preferência de analytics
  (auth)/               # login e convite/[token]
  (app)/                # onboarding, app, curriculum e providers (área autenticada)
  globals.css           # tokens utilitários, keyframes, .bubble, .dot-grid, .marquee, reduced motion
middleware.ts           # portão de UX: /app, /fala, /escuta, /escrita, /cartas,
                        # /onboarding, /sua-trilha, /providers e /lesson
components/
  app/                  # AppShell (sidebar/header/bottom nav) e DashboardProvider
                        # (a home recebe o painel já renderizado pelo layout SSR)
  home/                 # HomeDashboard (/app)
  practice/             # telas /fala, /escuta, /escrita e /cartas (abas de
                        # exercícios de teste e revisão de cartas)
  ui/                   # RichText (<hl>) e ProgressBar
  Navbar.tsx            # header sticky, menu mobile animado
  Hero.tsx              # headline com máscara, tilt 3D, seletor de idiomas
  Features.tsx          # 4 cards (Fala, Escuta, Escrita, Testes)
  Scrolly.tsx           # scrollytelling com pin do GSAP + mockups
  Bento.tsx             # gamificação: sequência, ranking, metas, skill tree
  Languages.tsx         # marquee de idiomas
  CtaStats.tsx          # CTA final + stats com count-up
  Footer.tsx
  Analytics.tsx         # banner de opt-in + início da coleta de Web Vitals
  ConsentPreferences.tsx  # estado do consentimento na página /privacy
  PillButton.tsx        # CTA com efeito magnético
  Logo.tsx, icons.tsx
  LenisProvider.tsx     # smooth scroll com lenis + GSAP importados sob demanda
  LocaleProvider.tsx    # useI18n(): locale, t(), setLocale()
  LocaleSwitcher.tsx    # seletor pt-BR/en-US
  LoginForm.tsx, InviteForm.tsx, OnboardingWizard.tsx
  ProvidersPanel.tsx, CurriculumPanel.tsx, LessonPlayer.tsx
  lesson/                # Speaking, Listening, Writing, Testing, áudio, gravação/STT
  mockups/              # Speaking, Listening, Writing, Testing, Waveform
lib/
  i18n/                 # locales/pt-BR.ts (tipa), en-US.ts, fallback pt-BR
  api.ts                # fetch /api/* com refresh automático
  lesson.ts             # payload do exercício por habilidade (skill, tiles, pares)
  analytics.ts          # consentimento em localStorage + envio anônimo de vitals
  lenis.ts              # singleton + scrollToId
  gsap.ts               # registro do ScrollTrigger
  ease.ts               # curvas compartilhadas
  confetti.ts           # burst via Web Animations API
  push.ts               # Web Push: service worker, assinatura e cancelamento
public/
  mascot.webp           # mascote (usado no Hero e no Logo; PNG antigo fica como reserva)
  sw.js                 # service worker: recebe push e trata o clique na notificação
  logo-full.jpg         # NÃO usado atualmente
  images/exercises/     # pacote estático de reserva dos exercícios de imagem (SVG)
api/
  app/auth/             # login, refresh, logout, cookies, deps e convites
  app/users/            # perfil, onboarding, membros, convites, export e exclusão
  app/i18n.py           # BCP-47, base do idioma, cobertura de idiomas, modo monolingual/bilingual
  app/models/           # User, AuthSession, Invite, ProviderCredential, ProviderRoute, conteúdo — UUIDv7 em BINARY(16)
  app/providers/        # catálogo, rotas por papel (routes.py), fallback, teste de conexão,
                       # BYOK, motor de voz local (kokoro.py) e geração de imagem
  app/content/          # seed versionado, esquemas e rotas de currículo/decks
  app/generation/       # blueprints por nível, prompts, validador, reparo, importação
                         # de currículo (PDF/DOCX/TXT/MD, texto e URL com proteção
                         # SSRF), programas, rotas e worker de geração em background
  app/media/            # cache de imagens em disco (hash prompt|size|model) e rota /media/images
  app/dashboard/        # GET /me/dashboard (home em uma chamada)
  app/notifications/    # inbox, inscrições Web Push (VAPID) e worker do lembrete diário
  app/tutor/            # chat, correção estruturada, TTS/STT e pontuação
  app/grading/          # correção híbrida dos exercícios (determinística +
                         # juiz LLM) e cache de vereditos
  app/gamification/     # XP, streak, selos, SRS (SM-2), ligas, missões
  app/analytics/        # POST /analytics/vitals (anônimo) e resumo p75 (owner)
  app/qdrant/           # client, embed (BGE-M3 híbrido denso+esparso), sync por outbox
                         # — grounding no tutor, worker contínuo e testes ainda pendentes
                         # (torch + sentence-transformers são extra opcional: uv sync --extra qdrant)
  app/security/         # Argon2id, JWT/refresh, limite de login, Fernet
  alembic/versions/     # 0001 identidade · 0002 idiomas · 0003 BYOK · 0004 conteúdo ·
                         # 0005 gamificação · 0006 decks/outbox · 0007 onboarding v2 ·
                         # 0008 provedor de inferência · 0009 rotas por papel ·
                         # 0010 imagens nos exercícios · 0011 programa personalizado ·
                         # 0012 último provedor/modelo da geração
                         # 0013 contadores diários + daily_goal_xp
                         # 0014 web vitals anônimos (opt-in)
                         # 0015 cartas de baralhos próprios + SRS
                         # 0016 Azure Speech no catálogo de provedores
                         # 0017 caderno de erros do aluno
                         # 0018 inbox de notificações
                         # 0019 certificados por idioma e nível
                         # 0020 inscrições Web Push
                         # 0021 correção híbrida + cache de vereditos
  tests/                # SQLite em memória + httpx assíncrono
  scripts/              # e2e_imagem.py (fluxo HTTP do papel `image`)
scripts/                # validação no browser (papéis, exercício de imagem, overflow,
                         # player por habilidade, seed oficial bilíngue) + limpeza
                         # do Docker + seed de teste
e2e/                    # Playwright: landing 390px + en-US, login, home, práticas, abas,
                        # onboarding (conta nova + Ollama Local), lição de escuta,
                        # consentimento de analytics e baralhos próprios
playwright.config.ts    # runner E2E (baseURL, locale pt-BR, chromium, global setup)
docker-compose.yml      # mysql :3310, api :8010, web (profile) :3110
models/kokoro/          # modelo do motor de voz local (fora do Git)
next.config.mjs         # rewrite /api/* → FastAPI
```

Versionado no Git (`main`); `.gitignore` cobre `node_modules/`, `.next/`, `*.tsbuildinfo`, `.env`, dumps, áudios e volumes. `.next/` e `node_modules/` são descartáveis e não devem ser versionados.

---

## 5. Convenções de código

- **Server components por padrão.** `"use client"` só onde há hooks, eventos ou animação (21 arquivos hoje).
- Conteúdo de listas (features, passos, cards, decks) fica em **arrays no topo do arquivo**, nunca hardcoded no JSX.
- TypeScript `strict`; sem `any` injustificado. Alias `@/*` → raiz.
- Tailwind **v3** com tokens em `tailwind.config.ts` (`theme.extend`). Sem CSS-in-JS.
- Ícones são SVGs próprios em `components/icons.tsx`. Não adicionar biblioteca de ícones.
- Imagens usam `<img>` puro (não há `next/image` no projeto).
- Animações: **apenas `transform` e `opacity`** em loops; `will-change` com parcimônia.
- `prefers-reduced-motion` é obrigatório em tudo que se move (CSS + `useReducedMotion` + `gsap.matchMedia`).
- Cleanup obrigatório: remover listeners, cancelar RAF, `ctx.revert()` em todo `gsap.context`.
- Scroll suave centralizado: use `scrollToId()` de `lib/lenis.ts`; não duplique lógica.
- Não adicione dependências sem necessidade real. O bundle da home é ~165 kB de First Load JS.
- **GSAP só por `import()` dinâmico** na landing (`Hero`, `Scrolly`, `CtaStats`, `LenisProvider`). Import estático de `@/lib/gsap` recoloca ~116 kB no carregamento inicial — `next/dynamic` não impede isso, porque o Next faz preload dos chunks renderizados no servidor.

---

## 6. Design system

Tokens em `tailwind.config.ts`:

```ts
tangerine: { DEFAULT: "#FF5A0A", light: "#FF7A33", dark: "#E64A00", tint: "#FFE9DC", soft: "#FFF5EE" }
ink: "#111111"   body: "#5C5C5C"   mist: "#F7F7F8"   line: "#EDEDED"

fontFamily: Poppins, system-ui, sans-serif
borderRadius: pill = 999px
boxShadow: card, lift, cta
```

Classes utilitárias em `app/globals.css`:

| Classe | Uso |
|---|---|
| `.eyebrow` | rótulo pequeno em maiúsculas |
| `.h2` | título de seção (34px → 44px) |
| `.hl` | destaque em laranja dentro do título |
| `.card` | card branco com sombra |
| `.bubble` | balão de fala com gradiente e sombra interna |
| `.dot-grid` | fundo pontilhado |
| `.marquee` | faixa infinita (pausa no hover) |
| `.preserve-3d` / `.backface-hidden` | utilidades 3D |

Tipografia: Poppins 400–800 via `<link>` do Google Fonts (não é `next/font`).

---

## 7. Idiomas e decisões editoriais

**Dois eixos independentes — nunca misturar:**

| Eixo | Campo | Quem define | Exemplo |
|---|---|---|---|
| Idioma da **interface** | `ui_language` | usuário (padrão `pt-BR`) | textos da home, enunciados, instruções, glossas, feedback, datas e números |
| Idioma **estudado** | `target_language` | usuário no onboarding | a frase avaliada, que permanece no idioma alvo |

A interface nasce com **pt-BR como principal** e **en-US como segundo idioma oferecido**, mas o sistema é aberto: qualquer código BCP-47 pode ser cadastrado depois (adicione um dicionário em `lib/i18n/locales/`). **Fallback técnico é sempre pt-BR**, nunca inglês. Textos em `lib/i18n/locales/*.ts`; sem texto hardcoded novo. A landing usa o bloco `landing.*` (também mockups e `/privacy`); títulos com destaque laranja usam o trio `titlePre`/`titleHl`/`titlePost`, e números seguem o `dictionaryLocale`.

Se `ui_language` e `target_language` tiverem a mesma base, o exercício é **monolingual** (leitura, gramática e pronúncia, sem tradução). A direção de toda tradução é `ui_language → target_language` — nunca um par fixo.

Regras que continuam valendo:

- **Marca não se traduz:** "Tangerine Talk".
- **Glossário pt-BR:** sequência (streak), selos (badges), baralho (deck), flashcards (mantido). Em en-US: streak, badges, deck, flashcards.
- **Frases de exemplo permanecem no idioma estudado:** `Buenos días`, `こんにちは`, `¿Dónde está la estación?`. O que se traduz são as **glossas/explicações** e os rótulos de idioma — sempre no idioma da interface.
- Os pares "espanhol → português" e "português → inglês" dos mockups da landing são **exemplos de marketing**, não regra do motor de lição.
- **Números/datas:** `Intl` com o locale ativo; pt-BR como padrão (2.615, 4,9).

**Idiomas estudados (decisão de 2026-11-28):** o produto atende apenas **pt-BR,
en-US, es-ES, fr-FR, it-IT, ja-JP e zh-CN** — a lista nasce da cobertura do TTS
local (Kokoro v1.0). Alemão e coreano saem da home, do onboarding e do seed
(`SUPPORTED_TARGET_LANGUAGES` em `api/app/i18n.py` é a fonte). A **home nunca cita
a engine de TTS**: mostra só os idiomas.

**Motor de voz local (Kokoro v1.0):** engine ONNX dentro da API, **sem chave**.
O modelo fica em `./models/kokoro` (volume `./models/kokoro:/models/kokoro:ro`),
instalado por `python -m app.cli download-kokoro` (checksum fixado no código).
`api/app/providers/kokoro.py` carrega o modelo sob demanda, sintetiza em
threadpool com semáforo (`KOKORO_MAX_CONCURRENCY`), cacheia o WAV por hash em
`KOKORO_CACHE_DIR` e devolve `audio/wav`. Vozes por idioma em
`catalog.py` (`_KOKORO_VOICES`); o fonema vem do espeak-ng embarcado no
`espeakng-loader`. Sem o modelo instalado, o motor aparece desabilitado na UI
("motor não instalado") e as rotas de TTS só falham com mensagem clara.
A home **nunca** cita o motor — só os idiomas.

---

## 8. Mapa das seções

| Seção | Arquivo | Efeitos |
|---|---|---|
| Navbar | `components/Navbar.tsx` | header sticky com sombra após scroll, menu mobile com `AnimatePresence` |
| Hero | `components/Hero.tsx` | headline com máscara (kinetic type), tilt 3D com perspective/translateZ, parallax de camadas, pílula com `layoutId` |
| Recursos | `components/Features.tsx` | reveal em cascata (`whileInView`) |
| Como funciona | `components/Scrolly.tsx` | ScrollTrigger com `pin`, barra de progresso, troca de mockups, passos clicáveis |
| Gamificação | `components/Bento.tsx` | bento grid, anel SVG (`pathLength`), confetti no clique, skill tree interativa |
| Idiomas | `components/Languages.tsx` | marquee CSS |
| CTA + stats | `components/CtaStats.tsx` | count-up com GSAP e locale pt-BR |
| Footer | `components/Footer.tsx` | — |

Âncoras: `#top`, `#features`, `#how-it-works`, `#gamification`, `#languages`, `#pricing`.
**Gap conhecido:** `#pricing` aponta para a seção de CTA (`CtaStats`), não existe página/tabela de preços.

---

## 9. Armadilhas conhecidas

1. **`build` com `dev` ativo corrompe o CSS** — ver seção 3.
2. **`.next` é descartável.** Se algo estranho acontecer, pare o dev, `rm -rf .next` e suba de novo.
3. **Framer Motion renderiza `opacity: 0` no SSR** para elementos com `initial`. Com JS desligado ou falha de hidratação, esses blocos ficam invisíveis. Não coloque conteúdo crítico de SEO dependente de `animate` sem fallback.
4. **ScrollTrigger + pin** cria um `pin-spacer`; chame `ScrollTrigger.refresh()` depois de fontes/imagens e sempre reverta com `ctx.revert()`.
5. **Strict Mode** roda efeitos duas vezes em dev — sem cleanup, triggers e listeners duplicam.
6. **Screenshot headless com `--virtual-time-budget` não reproduz animações corretamente** (pode parecer que o hero está vazio). Valide com Chrome real via CDP ou no navegador.
7. **Overflow:** a palavra "naturalmente." na headline a 44px cabe em 360px, mas fica no limite em 320px. Se a headline mudar, teste em 320/390px.
8. `tsconfig.tsbuildinfo` é artefato de build; pode ser apagado.
9. **Timeout de provedor:** o padrão do teste de conexão é curto (15 s) de propósito. A geração de lições usa `GENERATION_TIMEOUT_SECONDS` (180 s) e o chat do tutor `CHAT_TIMEOUT_SECONDS` (90 s) — nunca reaproveite o timeout do teste para uma chamada longa.
10. **Free tier do Groq:** 8 mil tokens por minuto. Uma lição gasta ~2.500–4.000 tokens, então 429 é normal: o worker espera o `Retry-After` e repete. Sem essa espera o programa morre na terceira lição.
11. **Chave mestra:** sem `APP_SECRET_KEY` no ambiente, a API grava uma chave persistente em `SECRET_KEY_FILE` (padrão `data/storage/app_secret_key`, no volume do Docker). Não apague esse arquivo: as chaves de provedor dos usuários dependem dele.
12. **Disco do Docker:** cada `docker compose build api` deixa a imagem anterior sem tag (12 GB enquanto a API carregava torch/CUDA) e a BuildKit guarda as camadas no cache de build. Rode `./scripts/limpar-docker.sh` depois dos builds. A imagem tem 466 MB porque o `Dockerfile` cria o usuário **antes** dos `COPY` (nunca troque por `chown -R /app`, que duplica o venv numa camada) e porque `torch`/`sentence-transformers` são extra opcional (`uv sync --extra qdrant`), não dependência de runtime.
13. **Idioma da interface:** o cookie de sessão (`tt_access`) é `httpOnly`, então o cliente **não** consegue detectá-lo em `document.cookie`. Para saber se há sessão, o servidor passa `hasSession` ao `LocaleProvider` — sem isso, o `localStorage` antigo sobrescrevia o idioma do servidor no primeiro render.
14. **Player por habilidade:** a comparação de respostas é determinística (`api/app/tutor/scoring.py`), sem LLM. Não troque por chamada de modelo: quebraria o offline e custaria uma chamada por exercício. O `skill` do exercício manda: se o `payload` não trouxer `skill`, `lib/lesson.ts` deduz pelo `type`.
15. **Gerador ≠ player:** `SKILL_EXERCISE_TYPES` (em `api/app/models/constants.py`) é o contrato do **gerador** (quais tipos o LLM pode emitir); `EXERCISE_TYPE_TO_SKILL` é o mapa canônico **tipo → habilidade do player**, com os legados do seed. Os dois não são a mesma lista: `translation` é legado do seed e conta como **Escrita**, mas o gerador usa `translate_write`. Mexer em um sem revisar o outro quebra a validação da lição gerada (`ExerciseDraft`).
16. **Enunciado do player:** `payload.instruction_key` marca os tipos cujo texto é montado no front (`flashcard`, `multiple_choice`, `translation`) — o `prompt` gravado no seed é literal em pt-BR e serve de fallback. O front cruza `item_id` (devolvido pela API) com `items[].gloss` e o nome do idioma-alvo (`language.*`) para compor a instrução no idioma da interface. Conteúdo gerado (sem `instruction_key`) mantém o `prompt` intacto. "Mostrar a resposta" só existe no `flashcard`.
17. **Seed oficial e legado:** o seed é aditivo e nunca apaga. Re-rodar `seed-content` atualiza `skill`/`payload`/tipos dos exercícios casados por ordem, mas unidades/lições de versões antigas continuam no banco (hoje: `es/saudacoes→apresentacoes` e `es/numeros`, 5 exercícios). O fallback por tipo cobre esses exercícios; não os apague sem confirmar que ninguém tem progresso.
18. **Onboarding não é "criar do zero" depois da primeira vez:** `POST /me/onboarding` reaproveita o programa ativo quando `(idioma, nível, modo, curriculum_document_id)` não mudou — e se ele estava `failed`/`partial`, só reenfileira o job (lições gravadas são puladas). Só uma mudança real cria programa novo e desativa o anterior; idioma removido é cancelado. Não volte a chamar `create_program` incondicionalmente: isso descartaria o aproveitamento e o "Tentar de novo" deixaria de ser retomável. O `OnboardingWizard` hidrata de `/me` + `/me/programs` + currículo ativo antes de liberar o avanço — sem esse prefill o formulário volta ao padrão e parece que a configuração se perdeu.
19. **Conteúdo por habilidade:** as telas `/fala`, `/escuta` e `/escrita` usam
    `GET /me/session?skill=…`; o seed oficial ganhou exercícios **derivados**
    (`read_aloud`, `listen_choose`, `translate_write`) para toda lição que não
    tinha aquela habilidade. São idempotentes e casados por ordem — não os apague
    nem mude a ordem sem rodar o seed de novo. A carta vale 5 XP e o exercício
    correto vale 10 (`XP_PER_CARD`/`XP_PER_EXERCISE`), e a lição fecha quando
    todos os exercícios dela foram tentados.
20. **Imagem do mascote:** o Hero e o Logo usam `mascot.webp` (33 KB) com `width`/`height` e `fetchPriority="high"`. Não volte para o PNG de 279 KB sem medir o LCP.
21. **`<main>` é único no layout raiz:** `app/layout.tsx` já envolve tudo em `<main id="main-content">`. O `AppShell` usa `<div>` para o conteúdo; não volte a colocar outro `<main>` ali (landmark aninhado quebra leitores de tela e o `getByRole('main')`).
22. **Provedor exibido ≠ provedor configurado:** `generation_jobs.last_provider` / `last_model` (migração `0012`) guardam quem **realmente** respondeu a última lição; `ProgramOut.provider_chain` é só a rota `text` configurada. Em cota estourada com fallback, os dois divergem — mostre o `last_*` como "gerando/gerado com" e a cadeia como "fallbacks".

23. **Conclusão de trilha por habilidade:** quando não há mais exercícios
    novos de uma habilidade nas lições liberadas, `GET /me/session` devolve
    `completed: true` e o front mostra a tela de conclusão em vez de repetir o
    último exercício. Não volte a devolver a última lição tentada como se fosse
    conteúdo pendente: isso fazia a tela parecer travada.
24. **Maestria e revisão:** as estrelas (0–3) são calculadas, não gravadas:
    `content/mastery.py` agrega `user_exercise_attempts` pelo **melhor**
    resultado de cada exercício (≥60% = 2, ≥90% = 3; concluir = no mínimo 1).
    Repetir exercício (`replay`) conta para as estrelas, mas **não paga XP nem
    missão** — `record_exercise_attempt` detecta a tentativa anterior. Não
    volte a pagar XP em repetição: vira fonte infinita de XP. Concluir a lição
    continua sendo o que desbloqueia a próxima; estrela nunca é portão.
25. **Missões por contador:** `speaking_ok`, `cards_streak` e `write_words` são
    reconciliadas por `sync_counter_missions` depois de cada tentativa/carta e
    pagam o XP uma única vez. O bônus de conclusão de lição também entra na liga.
26. **Home não pode carregar vazia:** `app/(learn)/layout.tsx` busca
    `/me/dashboard` no servidor com o cookie e passa `initialDashboard` ao
    `DashboardProvider`. Sem isso as listas de missões/liga/selos cresciam
    depois do fetch e o `/app` estourava o CLS (0,137 no desktop).
27. **Seed do E2E apaga tentativas:** `e2e/global-setup.ts` roda
    `scripts/seed-player-teste.py` dentro do container da API antes da suíte;
    o seed recria a unidade `player-teste` e as tentativas antigas somem de
    propósito. Sem isso o player abriria na tela de conclusão. O teste de
    onboarding usa Ollama Local (sem chave) e apaga a conta no fim.
28. **Banner de analytics nos E2E:** o banner de consentimento fica fixo no
    rodapé e pode cobrir botões. Os specs que não testam o banner chamam
    `disableAnalytics(page)` (`e2e/helpers.ts`), que grava "denied" no
    `localStorage` antes da primeira navegação. Não remova isso sem conferir
    os cliques no wizard e no player.
29. **Analytics não pode bloquear o app:** `web-vitals` é importado só depois
    do aceite (`lib/analytics.ts`); sem consentimento o pacote nem é baixado.
    Nenhum dado pessoal vai para `web_vitals` — mantenha assim.
30. **Texto crítico do Hero fica estático:** o parágrafo do Hero não entra em
    `motion.p`; animar opacidade atrasava o LCP mobile até o JS hidratar
    (3,4 s → 2,3 s). Mantenha o texto visível no SSR.
31. **Progresso da geração na home:** o painel (`components/ProgramProgress.tsx`)
    fica no `/app` logo abaixo do hero e lista **todos** os programas dos idiomas
    estudados (gerando + na fila). Ele avisa a home por callbacks: enquanto há
    programa pendente a trilha vazia diz "gerando" e o CTA do hero vira
    "Programa em preparação" (sem lição, `/fala` abriria vazia); ao terminar, a
    home recarrega o dashboard. Não monte o painel só em telas legadas: o
    `AppDashboard.tsx` antigo era código morto e foi removido.
32. **Trilha: abrir lição é link, prévia é inline:** em `/sua-trilha` o botão
    "Iniciar lição" navega para `/lesson/{id}` (o player). A prévia é ação
    secundária e renderiza **logo abaixo da própria lição**, com carregamento e
    erro no mesmo lugar. Não volte a renderizar a prévia no fim da página: o
    clique parecia não fazer nada. "Concluir lição" pelo painel foi removido de
    propósito — conclusão e XP só vêm do player.
33. **Push depende do par VAPID:** `data/storage/vapid_private_key.pem` (volume
    `api_storage`) é gerado no primeiro uso e identifica a instância nos
    serviços de push. **Não apague** esse arquivo: trocá-lo invalida todas as
    inscrições e o usuário precisa reativar o lembrete. O worker (`notifications/
    worker.py`) roda dentro da API e envia no fuso local gravado na inscrição —
    `PUSH_REMINDER_HOUR` (19) é a hora de referência. Push exige HTTPS ou
    `localhost`; em produção com HTTP o navegador não assina.
34. **STT: Whisper não aceita BCP-47 completo:** Groq/OpenAI esperam
    `language` em ISO-639-1 (`en`, `es`, `zh`). Mandar o locale da interface
    (`en-US`) devolve **400** e o player mostra "não foi possível transcrever".
    `stt_transcribe` reduz para a base antes de enviar; o Azure (tratado à
    parte) continua recebendo o locale completo.

35. **A nota do exercício é do servidor:** `POST /curriculum/exercises/{id}/attempt`
    recebe só a resposta e corrige em `app/grading/` (comparação determinística,
    expandindo contrações, e juiz LLM quando diverge ou é texto aberto). O campo
    `correct` do cliente só vale em payloads legados **sem** `answer`
    (`client_legacy`). O veredito do LLM fica em `exercise_grade_cache` por
    usuário + exercício + hash da resposta + versão do prompt; não pague duas
    vezes pela mesma dúvida nem compartilhe cache entre usuários. Falha do
    provedor cai na correção local com `degraded=true` — nunca derrube a
    tentativa por causa do juiz.

---

## 10. Próxima fase: a aplicação

A landing sugere o produto. Escopo de telas/recursos em `docs/plano-telas-e-recursos.md`; stack e decisões em `docs/arquitetura-e-tecnologias.md`.

**Stack já decidida (2026-11):** front Next.js separado do backend **FastAPI**, tudo em **Docker**; banco **MySQL**; vetorial **Qdrant**; cache/fila **Redis**; LLM com fallback Groq → Ollama Cloud → OpenRouter.

Status: **Fases 0–8 concluídas**. O app tem onboarding, login, convite,
i18n com pt-BR padrão/en-US secundário, BYOK por usuário (chave cifrada, teste
de conexão, fallback e modo offline) e conteúdo versionado no MySQL (unidades,
lições, exercícios, glossas por locale, decks oficiais e progresso por usuário)
com a tela `/curriculum` e o **player de lição `/lesson/{id}` com 4 habilidades**.
Gamificação completa: XP, streak, SRS (SM-2), selos, ligas semanais e missões.
Acessibilidade AA (color-contrast WCAG AA: 0 violações).

Roadmap **sugerido** — o que ainda não está fechado:

1. ✅ **Higiene do repositório** — licença MIT, SECURITY/CONTRIBUTING/CODE_OF_CONDUCT, `.gitignore`, gitleaks no CI
2. ✅ **Fundação do app** — i18n em `lib/i18n` (pt-BR padrão, en-US, extensível), `lib/api.ts` com refresh automático, middleware protegendo `/app`, `/onboarding`, `/curriculum` e `/providers`
3. ✅ **Auth e multiusuário** — backend + telas de login, cadastro público, convite e onboarding v3 em 6 ou 7 passos (idioma da interface, idiomas a estudar, provedores e modelos por papel, nível unitário ZERO/A1–C2, origem do programa e importação de currículo com prévia editável, meta diária)
   - onboarding v3: currículo por arquivo/texto/URL, outline revisável, programa e
     job por idioma; o anterior é desativado e os jobs pendentes são cancelados
4. ✅ **Núcleo de aprendizado — Fase 4 entregue**
   - player de lição com as 4 habilidades (fala, escuta, escrita, testes), consumindo o conteúdo da Fase 3
   - tutor de IA (chat, correção, TTS/STT, server-side, chave nunca no cliente), com retry e aviso de quota na cadeia BYOK
   - pronúncia: TTS/STT do provedor configurado com fallback para a Web Speech API
5. ✅ **Gamificação — Fase 5 entregue**
   - XP, streak (com selos 7/30/100), SRS (SM-2), ligas semanais (Bronze→Diamond), missões diárias
   - endpoints: `/gamification`, `/streak`, `/badges`, `/srs/due`, `/srs/review`, `/missions`, `/league/*`, `/leaderboard`
   - selos: first_lesson, first_deck, streak_7/30/100, conversations_1/25/50, week_league_win
6. ✅ **Conteúdo e trilha** — Fase 3 entregue
   - seed idempotente multi-idioma (ES, EN, FR, JA, ZH, IT e PT A1-B2; DE e KO
     fora do seed)
   - seed tolerante: item órfão (sem lição) é ignorado em vez de derrubar o seed
   - pré-requisito entre unidades, glossas resolvidas pelo `ui_language`, progresso por usuário em export/exclusão
   - tela `/curriculum`: "Iniciar lição" abre o player e a prévia inline; baralhos oficiais e decks próprios com importação
7. ✅ **Provedores de IA e multiusuário** — Fase 2 entregue
   - BYOK por usuário (Fernet), teste de conexão, modo offline
   - **credencial ≠ rota**: chave por provedor (`provider_credentials`) e rota por
     papel (`provider_routes`: `text`, `stt`, `tts`, `image`) com principal +
     fallbacks escolhidos pelo usuário
   - catálogo: Anthropic, Groq, Kokoro (local), Nvidia, Ollama Cloud, Ollama
     Local, OpenAI, OpenRouter (ordem alfabética na UI; Anthropic usa API própria)
   - **motor de voz local** (Kokoro/ONNX) no papel `tts`: sem chave, modelo em
     volume, cache em disco, vozes por idioma
   - **papel `image`** (só OpenAI, `gpt-image-1`): cache em disco por hash
     `sha256(prompt|size|model)` em `app/media/`, rota pública `/media/images/{hash}`,
     exercício novo `image_naming` (migration `0010`) e pacote estático de
     reserva em `public/images/exercises/`
   - convites por e-mail e isolamento entre membros
   - motor de lição consome a cadeia com retry e aviso de quota (Fase 4)
8. ✅ **Acessibilidade AA** — Fase 8 entregue
   - color-contrast WCAG AA: 0 violações (era 21+)
   - `<main>` landmark, `lang={locale}`, foco visível, labels ARIA
   - Paleta atualizada: tangerine dark/darker/lightBg, body/bodyLight

9. ✅ **Performance & Core Web Vitals** — Fase 9 entregue
   - ✅ LCP 2,3–2,4s, CLS ≤0,005 e TBT 0 no Lighthouse 12 (lab); INP em campo vem do RUM
   - ✅ lazy loading e bundle: landing 214 → 165 kB de First Load JS; seções
     abaixo da dobra com `next/dynamic` (SSR ligado) e GSAP/Lenis sob demanda
   - ✅ mascote em WebP (279 KB → 33 KB), dimensões no Hero e cache dos assets
   - ✅ Analytics opt-in (LGPD): banner, `web-vitals` sob demanda, endpoint anônimo, `/privacy`
   - ✅ Testes E2E (Playwright): landing, login, home, práticas, cartas,
     onboarding e lição (XP, conclusão e persistência)
   - ✅ Testes unitários de SM-2, nível, streak e liga (`tests/test_gamification.py`)
   - ✅ Migração copy landing → i18n (pt-BR/en-US), incluindo mockups e `/privacy`

10. ✅ **Conteúdo expandido** — Fase 10 entregue
    - Mais idiomas/níveis: seed oficial em A1-B2 para os 7 idiomas; C1-C2
      é gerado pelo LLM (blueprints por nível em `app/generation/blueprints.py`)
    - Painel admin de conteúdo: ✅ resumo por idioma + reaplicar seed (owner)
    - Importação de decks: ✅ CSV, JSON e Anki `.apkg` (SQLite legado)
    - Decks próprios do usuário: ✅ CRUD, cartas, SRS próprio e revisão

11. ✅ **Qdrant integração completa** — Fase 11 entregue
    - `app/qdrant/`: worker contínuo do outbox, busca híbrida (RRF), rotas
      `/search` e `/search/reindex` (owner)
    - Grounding do tutor em `app/tutor/grounding.py` (timeout, degradação silenciosa)
    - Reindexação blue/green por alias `content_current`
    - Testes com Qdrant em memória e embedder determinístico (`tests/test_qdrant.py`)

12. ✅ **TTS/STT dedicado & Pronúncia avançada** — Fase 12 entregue
    - Azure Speech para TTS (SSML) e STT; o navegador converte a gravação
      em WAV 16 kHz antes de enviar (`useRecorder.ts`)
    - Pronúncia: score 0–100 por palavra, sílabas e IPA (`app/tutor/phonemes.py`,
      espeak-ng via phonemizer que vem com o Kokoro)
    - Decisão de voz: toque-para-falar (padrão) + mãos livres com VAD;
      full-duplex fica fora do MVP
    - Feedback falado (TTS) na prática de fala

13. ✅ **Cenários/Roleplay & Conteúdo avançado** — Fase 13 entregue
    - Nivelamento em `/placement` (quiz por nível; grava o nível)
    - Cenários em `/roleplay` (persona e regras no servidor)
    - Caderno de erros em `/revisao` (abre no erro, resolve no acerto)
    - Progresso detalhado em `/progresso` (acerto e tempo por habilidade)

14. ✅ **Notificações & Social** (Fase 14 entregue)
    - ✅ Inbox de notificações no app (ex.: fim da liga) e **Web Push real**:
      service worker (`public/sw.js`), inscrição VAPID por aparelho e worker
      que envia o lembrete diário às 19h **no fuso local**, mesmo com o app fechado
    - ✅ Compartilhar conquistas (Web Share / copiar link)
    - ✅ Ligas com temporadas de 4 semanas, XP de pódio, promoção/queda e histórico

15. ✅ **Certificados & Avançado** — Fase 15 entregue
    - Certificados em `/certificado`: emissão por nível concluído, versão
      imprimível e verificação pública em `/verificar/{code}`
    - Múltiplos idiomas simultâneos: troca do idioma ativo no menu da conta
      (usa `study_languages` e os programas por idioma do onboarding)

**Decisões ainda abertas:** modelo de embedding (BGE-M3 vs. OpenAI) e tratamento da Fala offline (sem nota vs. alinhamento local). **Fechadas:** TTS/STT no Azure Speech, pronúncia determinística com IPA (espeak-ng, sem depender de Speechace), voz em toque-para-falar + mãos livres (full-duplex fora do MVP), idiomas da interface (pt-BR + en-US, extensível), idioma alvo genérico e par igual = deck monolingual. Detalhes em `docs/arquitetura-e-tecnologias.md` §13.

---

## 11. Regras para agentes

- Responda em **pt-BR**; nomes de código em inglês.
- Antes de reescrever copy, leia a seção 7 (decisões editoriais).
- Não remova animações, degradês ou o mascote sem pedido explícito.
- Ao mexer em layout: valide 390px e 1440px e confirme `scrollWidth === clientWidth`.
- Rode `npx tsc --noEmit` após mudanças de código.
- **Não rode `npm run build` com o dev ativo.**
- Mantenha `prefers-reduced-motion`, foco visível e labels ARIA.
- Se adicionar dependência, justifique e verifique o impacto no First Load JS.

---

## 12. Referências

- `docs/plano-telas-e-recursos.md` — rascunho de produto: inventário de promessas da landing, sitemap (~35 telas), recursos por domínio, priorização P0/P1/P2 e decisões pendentes.
- `docs/arquitetura-e-tecnologias.md` — stack decidida (Next + FastAPI + MySQL + Qdrant + Redis + Docker), implicações do MySQL, regras do Qdrant, IA/voz, riscos e decisões abertas.
- `docs/referencias-engenharia-ia.md` — o que aproveitar e o que evitar dos repositórios de estudo locais (assistente-suporte, avaliador-vendas, docling-service, dbscope, RAG avançado, LangGraph, SLM), com mapa módulo → referência e spikes recomendados.
- `docs/prompt-landing-page-efeitos-premium.md` — prompt/catálogo de efeitos de movimento, 3D e estética, com a arquitetura **índice (`/lab`) + uma página por efeito (`/lab/[slug]`)**, fichas técnicas e critérios de performance. Útil para evoluir a landing ou criar o laboratório de efeitos.

---

## 13. Repositório e ambiente

**Repositório público.** Tudo que entra no Git é visível para o mundo — trate cada commit como publicação.

- Layout: front (Next.js) na raiz e backend em `api/`; infraestrutura em `docker-compose.yml`.
- Para conferir o estado: `git status`, `git log --oneline -5`, `npm run dev`.
- **Nunca** versione `node_modules/`, `.next/`, `*.tsbuildinfo`, `.env`, dumps, áudios ou volumes (já cobertos pelo `.gitignore`).
- Configuração pessoal fica **fora** do repositório (`.env`, chaves SSH, arquivos de segredo).
- Antes de publicar, rode a verificação de segredos no histórico (ver `.github/workflows/ci.yml`).
- Não faça `git add/commit/push` sem confirmação explícita do mantenedor.
- **Tarefa final do projeto (ao concluir todas as fases):** apagar o repositório no
  GitHub, recriá-lo vazio e subir o histórico limpo — os SHAs antigos
  (`6be6a19`, `a93360a`) ainda são servidos por URL direta mesmo após o
  force-push. Lembrar ao usuário na hora e pedir confirmação antes de apagar.
