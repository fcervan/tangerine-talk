# Tangerine Talk

Tutor de idiomas com IA, **gratuito, open source (MIT) e auto-hospedável**.

Você usa seus próprios tokens — de provedores gratuitos ou pagos — ou roda
**100% offline com Ollama**. Cada pessoa da casa tem sua própria conta, seu
próprio progresso e sua própria chave.

> **Estado atual:** landing concluída e **Fases 1–15 concluídas**: identidade,
> convites, papéis `owner`/`member`, onboarding, BYOK (chave por usuário,
> criptografada, com teste de conexão e fallback), **conteúdo versionado**
> (trilha com pré-requisitos, lições, exercícios, glossas por idioma da interface
> e baralhos oficiais), **tutor de IA** (chat, correção, TTS/STT), **gamificação**
> (XP, streak, SRS, selos, ligas e missões), **Qdrant** (índice derivado,
> embedding híbrido, busca e grounding no tutor), **Web Push** (service worker e
> lembrete diário que chega com o app fechado) e acessibilidade AA. **Fase 9:** landing com 165 kB de First Load JS (GSAP/Lenis
> sob demanda), Web Vitals anônimos com opt-in, `/privacy`, copy da landing em
> pt-BR/en-US e 11 testes E2E.
> Há telas de login, convite, onboarding, `/sua-trilha` e `/providers`. A área
> autenticada foi redesenhada no padrão do protótipo: home em `/app` (meta de XP,
> sequência, trilha, missões, liga e selos) e uma tela por habilidade —
> `/fala`, `/escuta`, `/escrita` e `/cartas` — com pontuação determinística,
> correção estruturada e progresso por usuário. As telas de habilidade seguem a
> **lição atual da trilha** (sem pular adiante) e avisam quando a habilidade não
> existe ou já acabou naquela lição. `/cartas` é a revisão de cartas (SRS); os
> exercícios de teste da lição ficam no player. O player `/lesson/{id}` é o
> destino do nó da trilha e reúne as quatro habilidades. **Entrevistas com IA**
> (`/entrevistas`): conversa falada com o mascote como entrevistador — etapas
> guiadas com o que o aluno já aprendeu, entrevistas generativas por currículo
> profissional (CV), por descrição de vaga e aberta (geradas uma vez pelo
> provedor de texto do usuário), **modo contínuo (full-duplex)** que escuta
> sozinho e aceita interrupção da IA, relatório com nota e XP, currículo
> profissional (CV) e **gravação em vídeo** da chamada (câmera + microfone com
> a voz da IA mixada), com painel de vídeos, cotas, player, tamanho do arquivo,
> limpeza de parciais e exclusão da gravação.
>
> **Configuração de modelos:** credencial (chave por provedor) é diferente de rota
> (provedor + modelo + voz por papel). Papéis: `text`, `stt`, `tts` e `image`.

## Por que existe

Aprender idioma custa caro justamente para quem mais precisa. O Tangerine Talk
não vende assinatura: o projeto é o software, e o custo é o que você já paga (ou
não paga) pelo provedor de IA que escolher.

## Stack

| Camada | Tecnologia |
|---|---|
| Front (landing + app) | Next.js 14 · React 18 · TypeScript · Tailwind v3 · Framer Motion · GSAP · Lenis |
| Backend | FastAPI · Python 3.12 · SQLAlchemy async · Alembic |
| Banco | MySQL 8.4 |
| Vetorial (RAG) | Qdrant (Fase 6: índice derivado, sync via outbox) |
| Cache/fila | Redis (opcional) |
| Infra | Docker Compose |

## Rodando

### Front (landing + app)

```bash
npm install
npm run dev     # http://localhost:3000
```

Rotas: `/` (landing), `/privacy`, `/login`, `/cadastro`, `/convite/{token}`,
`/onboarding`, `/app`, `/cartas`, `/sua-trilha`, `/idiomas`, `/revisao` (as antigas `/curriculum`, `/fala`, `/escuta` e `/escrita` redirecionam para `/sua-trilha`)
e `/providers`.
Todas as rotas autenticadas exigem sessão; o middleware redireciona para o
login.

### Backend + banco

```bash
cp .env.example .env          # preencha as senhas e APP_SECRET_KEY
docker compose up -d --build  # api em :8010, mysql em 127.0.0.1:3310
docker compose exec api alembic upgrade head
docker compose exec api python -m app.cli create-owner \
  --email voce@exemplo.com --name "Seu Nome" --generate
curl http://localhost:8010/ready
```

O `--generate` cria e mostra a senha **uma única vez**. Sem ele, o comando pede
a senha no terminal. Não existe usuário nem senha padrão.

Convites para outras pessoas da casa:

```bash
docker compose exec api python -m app.cli invite --email pessoa@exemplo.com
```

Sem SMTP configurado, o link aparece no terminal para você enviar manualmente.
Com SMTP, o owner também pode gerar convites por `POST /invites`.

### Motor de voz local (Kokoro)

A voz das lições pode ser gerada **no seu próprio servidor**, sem chave de API
e sem custo por requisição. O motor (Kokoro v1.0) roda dentro do processo da
API, em ONNX, e cobre os 7 idiomas do produto.

O modelo **não entra na imagem** — ele fica num volume local:

```bash
# baixa o modelo e as vozes (≈350 MB) para ./models/kokoro
docker compose exec api python -m app.cli download-kokoro

# confere a instalação
docker compose exec api python -c "from app.providers import kokoro; print(kokoro.is_available())"
```

Depois é só escolher **Kokoro (local)** no papel “Texto → fala” em `/providers`
(ou no onboarding). O selo “Grátis · roda no servidor” aparece na tela; o
modelo é carregado sob demanda e o áudio é cacheado em disco por hash da
frase, então repetir a mesma lição não paga inferência de novo. Números longos
como telefones (`11993774082`) são falados dígito a dígito: o texto é espaçado
só na hora de sintetizar, então a transcrição na tela não muda.

| Variável | Padrão | Para quê |
|---|---|---|
| `KOKORO_ENABLED` | `1` | `0` desliga o motor local |
| `KOKORO_MODEL_PATH` | `/models/kokoro/kokoro-v1.0.onnx` | arquivo do modelo |
| `KOKORO_VOICES_PATH` | `/models/kokoro/voices-v1.0.bin` | vozes do modelo |
| `KOKORO_CACHE_DIR` | `/app/data/storage/kokoro` | cache de áudio |
| `KOKORO_SPEED` | `1.0` | velocidade da fala |
| `KOKORO_MAX_CONCURRENCY` | `2` | sínteses simultâneas |

Fora do Docker, aponte `KOKORO_MODEL_PATH` e `KOKORO_VOICES_PATH` para os
arquivos em `./models/kokoro`. Sem o modelo instalado, o motor aparece
desabilitado na tela com o aviso “motor não instalado” — nada quebra.

### Banco: local x produção

O schema é criado **somente pelas migrações Alembic**. A aplicação nunca cria
tabelas em runtime e não exige permissões de DDL no dia a dia — apenas no
momento do `upgrade`.

- **Local:** `docker compose up -d --build` sobe o MySQL em `127.0.0.1:3310`
  com as credenciais de exemplo do `.env.example`. A API fala com `mysql:3306`
  pela rede interna do Compose.
- **Produção com MySQL existente:** defina `DATABASE_URL` no `.env` apontando
  para o seu servidor e use o override, que remove a dependência do banco local:

  ```bash
  docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build api
  docker compose -f docker-compose.yml -f docker-compose.prod.yml exec api alembic upgrade head
  docker compose -f docker-compose.yml -f docker-compose.prod.yml exec api \
    python -m app.cli create-owner --email voce@exemplo.com --name "Seu Nome" --generate
  ```

  O **banco lógico** precisa existir antes (`CREATE DATABASE tangerine CHARACTER
  SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;`). Tabelas, colunas e índices vêm das
  migrações. Não é preciso informar credenciais ao projeto — elas ficam só no
  `.env` do servidor, fora do Git.

Além do owner e dos convites, criados pela CLI, o conteúdo oficial entra por
seed versionado e **nunca automático** (ver "Conteúdo e trilha" abaixo).

### Conteúdo e trilha (Fase 3)

O conteúdo oficial é **código versionado** (`api/app/content/seed.py`), aplicado
ao MySQL por migração (`0004`) e seed explícito — nunca em runtime, nunca por
upload. O seed é idempotente: rodar de novo não duplica nada.

```bash
docker compose exec api python -m app.cli seed-content
```

O primeiro conteúdo é espanhol A1: 10 unidades, 18 lições, 65 itens, 50 exercícios
e 2 decks oficiais. Unidades e lições são publicadas por `is_published`; uma
unidade só abre quando **todas** as lições da anterior foram concluídas. O XP da
lição é creditado uma vez (reconcluir não duplica) e o progresso é por usuário.
O seed é tolerante: conteúdo órfão (item sem lição) é ignorado em vez de
derrubar o carregamento.

O seed ativo cobre espanhol, inglês, francês, japonês e chinês. Alemão e coreano
permanecem no arquivo apenas como histórico — o produto não os atende enquanto o
TTS local não cobrir esses idiomas. Português e italiano já são aceitos pelo
produto, mas ainda não têm trilha no seed (a tela mostra "sem conteúdo" até
existir).

As frases ficam sempre no **idioma estudado**. As glossas são resolvidas pelo
`ui_language` na ordem: locale exato → mesma base BCP-47 → `pt-BR` → primeiro
disponível. Assim, a mesma lição atende interface em pt-BR ou en-US sem traduzir
a frase avaliada.

Cada exercício oficial é gravado com a **habilidade** (`skill`) derivada do tipo —
`translation` (legado do seed) conta como Escrita — e com
`payload.instruction_key` nos tipos cujo enunciado é montado no front
(`flashcard`, `multiple_choice`, `translation`). O `prompt` do seed fica como
texto literal em pt-BR; o player compõe a instrução no idioma ativo a partir da
glosa do item e do nome do idioma-alvo. Re-rodar o seed atualiza `skill`/`payload`
sem duplicar exercícios.

| Rota | O que faz |
|---|---|
| `GET /curriculum/languages` | idiomas habilitados pelo usuário que têm conteúdo publicado (o código do usuário é preservado: `es-ES` em vez de `es`) |
| `GET /me/languages` | todos os idiomas suportados, marcando habilitados, idioma ativo, nível e status do programa |
| `POST /me/languages` | habilita um idioma no nível escolhido e enfileira o programa (`{"language":"fr-FR","level":"A1"}`) |
| `DELETE /me/languages/{language}` | desabilita o idioma, cancela/desativa o programa e troca o idioma ativo se preciso (não remove o último) |
| `GET /curriculum?target_language=es` | unidades, lições e status (`locked`, `available`, `completed`); 403 se o idioma não estiver em `study_languages` |
| `GET /curriculum/units/{id}` | detalhe da unidade (403 se bloqueada) |
| `GET /curriculum/lessons/{id}` | itens com glosa + exercícios (403 se bloqueada) |
| `POST /curriculum/lessons/{id}/complete` | registra conclusão e XP (nota = média das tentativas) |
| `POST /curriculum/exercises/{id}/attempt` | registra a tentativa: 10 XP por acerto, contadores do dia, missão da habilidade e conclusão automática da lição |
| `GET /exercises/{id}/image` | imagem do exercício de imagem (gera sob demanda e cacheia) |
| `GET /decks?target_language=es` | baralhos oficiais do idioma + os próprios do usuário (cai para o código-base, ex.: `es-ES` → `es`) |
| `POST /decks` · `PATCH/DELETE /decks/{id}` | cria, renomeia e apaga um baralho próprio (só o dono) |
| `POST /decks/{id}/cards` · `DELETE /decks/{id}/cards/{card_id}` | cartas do baralho próprio (frente, verso e exemplo) |
| `POST /decks/{id}/import` | importa cartas de CSV ou JSON; frentes repetidas são ignoradas |
| `POST /decks/{id}/import/anki` | importa um `.apkg` do Anki (frente/verso em texto; cartas repetidas são puladas) |
| `GET /admin/content/summary` | unidades, lições, itens e exercícios por idioma (só `owner`) |
| `POST /admin/content/seed` | reaplica o seed oficial idempotente (só `owner`) |
| `GET /decks/{id}/due` | cartas vencidas (ou nunca revisadas) do baralho próprio |
| `GET /decks/{id}` | cartões com glosas no idioma da interface |
| `POST /decks/{deck_id}/review` | "Errei/Acertei" de uma carta (`item_id` oficial ou `card_id` próprio): 5 XP, contadores do dia e SRS (SM-2) automático |
| `GET /me/session?skill=speaking` | fila de exercícios de uma habilidade **na lição atual da trilha**, sem pular adiante; devolve `skill_missing`, `skill_done` e o progresso da lição inteira, além de `completed: true` quando a trilha acaba |
| `GET /me/session?skill=speaking&replay={lesson_id}` | revisão de uma lição concluída (estrelas), sem XP nem missão |
| `GET /me/dashboard` | tudo o que a home mostra: streak, XP do dia/semana, trilha, missões, selos e liga |
| `GET /me/certificates` · `POST /me/certificates` | certificados emitidos e níveis concluídos prontos para emitir |
| `GET /certificates/verify/{code}` | verificação pública do certificado pelo código impresso |
| `GET /me/notifications` · `POST /me/notifications/{id}/read` · `POST /me/notifications/read-all` | inbox interno (ex.: fechamento da liga) |
| `GET /me/notifications/push/key` · `POST /me/notifications/push/subscribe` · `POST /me/notifications/push/unsubscribe` · `POST /me/notifications/push/test` | Web Push: chave VAPID, inscrição do navegador, cancelamento e envio de teste |
| `GET /me/errors` · `POST /me/errors/{id}/resolve` | caderno de erros: exercícios errados com contexto e resolução manual |
| `GET /me/progress` | acerto, tentativas e tempo médio por habilidade |
| `GET /placement` · `POST /placement` | perguntas de escolha por nível e correção que grava o nível estimado |
| `GET /roleplay/scenarios` · `POST /roleplay/{slug}` | cenários de conversação com persona definida no servidor |
| `POST /analytics/vitals` | métrica anônima de Web Vitals (só com opt-in): métrica, valor, classificação e rota normalizada |
| `GET /analytics/vitals/summary` | p75/média por métrica nos últimos dias (só `owner`) |

O progresso de lição e as tentativas por habilidade entram em `GET /me/export` e
são apagados em `DELETE /me`.
A tela `/sua-trilha` mostra apenas os idiomas habilitados pelo usuário: "Iniciar lição" abre o player e a prévia abre inline na própria lição, além dos baralhos oficiais e dos decks próprios. Idiomas fora de `study_languages` são recusados pela API (`403`). A tela `/idiomas` (link no menu da conta) permite habilitar outros idiomas — perguntando o nível do novo programa e disparando a geração em segundo plano — e desabilitar idiomas, removendo-os da trilha.

### Home e telas por habilidade

A área autenticada usa o layout de aplicativo (`components/app/AppShell.tsx`):
sidebar de 248 px no desktop, header compacto e navegação inferior fixa no
celular. `GET /me/dashboard` entrega todos os números da home em uma chamada
(streak, XP de hoje/semana, trilha com progresso por exercício, missões, selos e
liga). O layout `app/(learn)/layout.tsx` busca esse painel **no servidor**,
usando o cookie da sessão, e entrega os dados já renderizados ao
`DashboardProvider`; se a API falhar, o cliente tenta de novo. Isso elimina o
layout shift da home e adianta o LCP.

O menu principal tem cinco itens: **Início** (`/app`), **Sua trilha**
(`/sua-trilha`), **Cartas** (`/cartas`), **Entrevista** (`/entrevistas`) e
**Revisão** (`/revisao`). As antigas
telas por habilidade (`/fala`, `/escuta`, `/escrita`) foram absorvidas pelo
player da trilha (`/lesson/{id}`), que reutiliza os cartões de prática e
termina na tela de finalização (`ExerciseSummary`) com placar e faixa de elogio;
as rotas antigas redirecionam para `/sua-trilha`.

| Tela | Arquivo | O que faz |
|---|---|---|
| `/app` | `components/home/HomeDashboard.tsx` | saudação, meta de XP, sequência, progresso da geração do programa por idioma, trilha, missões, liga e selos |
| `/sua-trilha` | `components/CurriculumPanel.tsx` | trilha dos idiomas habilitados, baralhos oficiais e decks próprios; abre o player em `/lesson/{id}` |
| `/idiomas` | `components/LanguagesPanel.tsx` | habilita/desabilita idiomas estudados; ao habilitar, pergunta o nível e enfileira o programa |
| `/lesson/{id}` | `components/LessonPlayer.tsx` | player da lição com os cartões de fala, escuta, escrita e testes (`components/practice/*`) e resumo final |
| `/cartas` | `components/practice/CardsPractice.tsx` | revisão de cartas (baralho oficial ou próprio, virar carta e Errei/Acertei, SRS) |
| `/revisao` | `app/(learn)/revisao/page.tsx` | caderno de erros do aluno |
| `/entrevistas` | `components/interviews/InterviewCenter.tsx` (+ `useInterviewMedia.ts`) | entrevista falada com IA (etapas guiadas), gravação em vídeo, painel de vídeos com cotas/limpeza, relatório, histórico e currículo profissional |

As telas de prática (`SpeakingPractice`, `ListeningPractice`, `WritingPractice`,
`TestingPractice`) continuam existindo como componentes, mas o fluxo principal
é o player da trilha. Decisões que valem para elas:

- a meta diária é em **XP** (`user_gamification.daily_goal_xp`, padrão 50); os
  minutos continuam só como estatística;
- `user_daily_stats` (migração `0013`) guarda o recorte diário que a home usa
  (XP, cartas, acertos de fala e palavras escritas);
- a lição fecha automaticamente quando **todos** os exercícios dela foram
  tentados, já que agora as habilidades estão em telas separadas;
- ao acabar os exercícios de uma habilidade nas lições liberadas, `GET /me/session`
  devolve `completed: true` e a tela mostra a conclusão em vez de repetir o
  último exercício;
- **maestria por lição**: 1 a 3 estrelas calculadas das tentativas (vale o
  melhor resultado de cada exercício; ≥60% = 2, ≥90% = 3). Concluir libera a
  próxima lição como antes — as estrelas incentivam revisar, não travam;
- **revisão** (`replay`): refazer uma lição concluída conta para as estrelas,
  mas não paga XP nem missão de novo (evita farm). A tela da habilidade mostra
  as lições revisáveis com as estrelas atuais;
- a barra da tela de prática mostra o título da lição, a unidade, "lição N de
  M", estrelas, o progresso da lição inteira e a próxima unidade bloqueada, com
  atalhos para a trilha (`/sua-trilha`) e para o player (`/lesson/{id}`); a home mostra
  as estrelas e os chips por habilidade em cada lição;
- a fila para na lição atual: quando a habilidade não existe ali, a tela mostra
  `skill_missing`; quando todos os exercícios daquela habilidade já foram
  tentados, mostra `skill_done` com o atalho para a lição completa — em vez de
  saltar para outra lição;
- a home mostra, por lição, quantos exercícios de cada habilidade existem e
  quantos já foram feitos (a lição mistura as quatro habilidades de propósito);
- quando a tentativa fecha a lição, as quatro telas avisam com o bônus de XP
  (`lesson_completed`/`lesson_xp`), não só os testes;
- missões por contador (`speaking_ok`, `cards_streak`, `write_words`) são
  reconciliadas no backend a cada tentativa/carta e pagam o XP uma única vez;
- a correção de escrita é **híbrida e feita no servidor** (`app/grading/`):
  a comparação determinística resolve o caso comum (incluindo contrações,
  `What's` = `What is`); quando a resposta diverge ou é texto aberto, o juiz
  semântico (`chat_with_fallback(task="correction")`, temperatura 0) decide com
  o contexto do exercício e o veredito fica em cache (`exercise_grade_cache`).
  Sem provedor, timeout ou JSON inválido, vale a correção local e a UI avisa;
- o cliente **não decide mais a nota**: `POST /curriculum/exercises/{id}/attempt`
  recebe só a resposta, calcula `correct`/`score`, devolve feedback, resposta
  esperada e ajustes, e grava `graded_by`/provedor/modelo na tentativa. Payloads
  legados sem `answer` ainda aceitam `correct` (`client_legacy`);
- o seed oficial ganhou exercícios **derivados** das 4 habilidades (falar, ouvir
  e traduzir cada item), idempotentes e casados por ordem, para que `/fala`,
  `/escuta` e `/escrita` tenham conteúdo em toda lição. Os itens derivados são
  rotacionados por lição e os distratores variam (a alternativa correta não fica
  sempre na primeira posição);
- a fila de uma habilidade **deduplica** o mesmo item repetido na lição e fica
  escopada na lição atual: o menu nunca abre uma lição diferente da trilha.

### Player por habilidade (`/lesson/{id}`)

O player despacha cada exercício pela **habilidade** (`skill`), com a
interface traduzida no idioma ativo (pt-BR ou en-US):

| Habilidade | Tipos de exercício | Como o aluno responde |
|---|---|---|
| **Fala** | `read_aloud`, `repeat_after`, `answer_spoken` | grava → STT do provedor → nota palavra a palavra |
| **Escuta** | `listen_choose`, `listen_type`, `dictation` | ouve o áudio → escolhe ou escreve o que ouviu; no ditado, **Ver Transcrição** aparece após verificar |
| **Escrita** | `sentence_tiles`, `order_words`, `fill_blank`, `translate_write`, `translation` | monta a frase, completa a lacuna ou traduz |
| **Testes** | `multiple_choice`, `matching`, `flashcard`, `image_naming` | alternativa, pares, resposta curta ou imagem |

Regras:

- a comparação base é **determinística** (`answers_equivalent`, em
  `app/tutor/scoring.py`): ignora acentos, pontuação, caixa e expande contrações
  do idioma estudado; o juiz semântico só entra quando ela não basta;
- a **fala** usa o STT configurado e, se ele falhar, o reconhecimento de voz do
  navegador; sem microfone, o aluno pode digitar a resposta;
- o **áudio** usa o TTS configurado (incluindo o Kokoro local) e cai para a voz
  do navegador quando não há rota; antes da síntese, sequências longas de
  dígitos (telefones e códigos, contínuas ou formatadas) são separadas por
  espaços para o motor falar dígito a dígito — a transcrição exibida continua
  com o texto original (`speech_text.py` e `lib/speech.ts`);
- cada resposta confirmada vira uma linha em `user_exercise_attempts`, dá
  **10 XP** quando acerta e avança a missão diária da habilidade;
- o enunciado de `flashcard`, `multiple_choice` e `translation` é montado no
  idioma da interface (`lesson.whatIsTranslation`, `lesson.howDoYouSay`,
  `lesson.translateTo`), usando a glosa do item; os demais tipos usam o `prompt`
  pronto do conteúdo;
- "mostrar a resposta" existe **só no flashcard** — nos outros tipos revelaria a
  nota antes da tentativa; na escuta sem alternativas (ditado), a transcrição do
  áudio pode ser revelada pelo botão **Ver Transcrição** depois da verificação,
  em acerto ou erro;
- a nota da lição (em `complete`) é a média das tentativas registradas.

| Arquivo | Papel |
|---|---|
| `components/LessonPlayer.tsx` | orquestra a lição: progresso, dica, conclusão |
| `components/lesson/SpeakingExercise.tsx` | fala: gravação, STT e nota por palavra |
| `components/lesson/ListeningExercise.tsx` | escuta: áudio, alternativa ou ditado |
| `components/lesson/WritingExercise.tsx` | escrita: blocos, lacuna e tradução |
| `components/lesson/TestingExercise.tsx` | testes: alternativa, pares, flashcard e imagem |
| `components/lesson/useRecorder.ts` | gravação + STT (com fallback do navegador) |
| `components/lesson/AudioPlayButton.tsx` | TTS (com fallback do navegador) |
| `lib/lesson.ts` | leitura do `payload` do exercício por habilidade |

Validação no browser (precisa da API e do front no ar):

```bash
# cria um usuário de teste com uma lição de 14 exercícios (um de cada tipo)
cd api && PYTHONPATH=. uv run python ../scripts/seed-player-teste.py

# percorre a lição respondendo tudo e confere overflow em 390/1440
E2E_LESSON_ID=<id> node scripts/validar-player.js
E2E_LESSON_ID=<id> E2E_LOCALE=en-US E2E_WIDTHS=390 node scripts/validar-player.js

# conteúdo oficial: confere o enunciado bilíngue e o "mostrar a resposta"
node scripts/validar-seed-oficial.js
E2E_LOCALE=en-US node scripts/validar-seed-oficial.js
```

### Geração de conteúdo personalizado

A migração `0011` preparou o banco. O onboarding cria o programa e o job
(`queued`); um **worker** roda dentro da API (`generation_worker_enabled`),
consome a fila e grava as unidades, lições, itens e exercícios no MySQL.

| Arquivo | Conteúdo |
|---|---|
| `blueprints.py` | plano fixo por nível: 5 unidades, 20 lições e 240 exercícios por nível |
| `schemas.py` | contratos Pydantic do plano, do outline, da lição e da resposta do judge |
| `prompts.py` | prompts de plano, lição, outline do currículo e validação |
| `validator.py` | validação determinística antes do LLM-as-judge |
| `repair.py` | correções automáticas dos erros mecânicos do modelo |
| `curriculum.py` | extração de PDF/DOCX/TXT/MD, texto colado e URL; outline por LLM com reserva heurística |
| `service.py` | criação do `LearningProgram`, fila de `GenerationJob` e payload da UI |
| `router.py` | rotas `/me/curriculum/*` e `/me/programs/*` (listar, detalhe, retry, cancelar) |
| `api_schemas.py` | contratos HTTP da importação e dos programas (inclui `provider_chain` e o último provedor/modelo usado) |
| `worker.py` | fila, plano, geração por lição, validação, persistência, heartbeat e retomada |

A importação aceita arquivo (PDF, DOCX, TXT, MD; até 5 MB), texto colado ou URL
pública. A URL é buscada no servidor com proteção contra SSRF (só http/https,
DNS conferido, IP privado/loopback/link-local/metadata bloqueado, até 3
redirecionamentos, 10 s e 5 MB, sem cookies ou JavaScript). Sites que exigem
login — como o LinkedIn — podem bloquear a leitura; nesse caso a UI orienta a
colar o texto ou enviar o arquivo. O outline sai de um LLM quando há rota de
texto configurada e, se não houver, de uma divisão automática em cinco unidades;
em ambos os casos o usuário edita a prévia antes de confirmar.

No onboarding, cada idioma estudado ganha um programa. O primeiro usa o
currículo importado; os demais entram na fila com o blueprint do nível (o
material é de um idioma só).

Salvar a configuração de novo **reaproveita** o programa quando idioma, nível,
modo e currículo não mudaram: se ele estava `failed`/`partial`, o job volta para
a fila e a geração continua de onde parou (as lições já gravadas são puladas).
Só uma mudança real de configuração cria um programa novo e desativa o anterior;
um idioma removido da seleção tem o programa cancelado. Por isso o botão do
`/app` se chama "Editar configuração" — abrir e salvar sem alterar nada não
descarta o que já foi gerado.

O painel de geração mostra qual **provedor e modelo** responderam a última lição
(`generation_jobs.last_provider` / `last_model`, migração `0012`) e a cadeia de
fallback configurada para o papel `text`. Quando a cota do principal estoura, o
fallback assume e o painel passa a exibir o provedor que de fato respondeu.

O worker processa um job por vez, em etapas: `planning` (cria as 5 unidades),
`generating` (uma lição por chamada, com 12 exercícios) e `ready`. Cada lição
passa pelo validador determinístico antes de ser gravada; se o modelo devolver
algo fora do contrato ou da distribuição de habilidades, há uma segunda
tentativa com a lista de erros no contexto. No modo currículo, exercícios e
itens sem `source_ref` herdam a seção aprovada no outline, e o worker envia ao
modelo o trecho do material em torno daquela seção. Se o material rendeu menos
de cinco unidades, completa com "Prática e revisão".

Além da validação por lição, o worker acompanha o vocabulário já gravado no
programa: a mesma resposta pode aparecer no máximo duas vezes e lições de
revisão ficam fora do limite. O prompt também pede vocabulário novo a cada
lição, e a fila do aluno deduplica o que ainda repetir.

**Resiliência com provedores lentos ou limitados.** A geração usa timeouts
próprios (`GENERATION_TIMEOUT_SECONDS`, padrão 180 s), bem acima do limite do
teste de conexão (`PROVIDER_TIMEOUT_SECONDS`, 15 s) e do chat do tutor
(`CHAT_TIMEOUT_SECONDS`, 90 s). Erro transitório — cota esgotada (429), timeout
de rede ou 5xx — é repetido com backoff exponencial, respeitando o
`Retry-After` do provedor (`GENERATION_REQUEST_RETRIES`, padrão 4). Chave
recusada e erro de requisição (400/404) não são repetidos: só o usuário resolve.
Uma lição que falha não derruba as outras: o programa termina `partial` com a
lista do que faltou e o botão "Tentar de novo" gera só as lições restantes.
Modelos de raciocínio (`gpt-oss`, `qwen3`, `o1/o3/o4`) recebem
`max_completion_tokens` e `reasoning_effort=low`, o que economiza tokens e
latência.

**Reparo antes da validação.** O modelo erra em detalhes mecânicos — blocos que
não formam a resposta, `answer` vazio, transcrição normalizada faltando,
alternativas curtas, `matching` sem pares. O `repair.py` corrige isso sem
chamar o modelo de novo: os blocos viram as palavras da resposta, a
transcrição normalizada é recalculada, o áudio e o `payload.expected` são
preenchidos, os pares do `matching` saem do vocabulário da lição (com a
resposta montada a partir deles) e um exercício de alternativas quebrado vira
um tipo simples da mesma habilidade (`listen_choose` → `listen_type`,
`multiple_choice` → `flashcard`). Só o que exige juízo — enunciado repetido,
resposta longa demais para o nível — volta para o modelo com a lista de erros.
O limite de palavras por nível não vale para o `matching`: ali o aluno liga
pares, não digita a resposta.

O job é retomável: lições já gravadas são puladas, jobs sem heartbeat por 30
minutos voltam para a fila e, no arranque da API, jobs órfãos de um processo
anterior voltam imediatamente. Sem provedor de texto, o job falha com mensagem
clara e o painel oferece "Tentar de novo".

**Tempo de geração.** Um programa são 20 lições e 240 exercícios, o que dá
algo entre 10 e 20 minutos. No free tier do Groq (8 mil tokens por minuto) a
cota estoura com frequência: por isso o retry automático existe — o painel
mostra o progresso e a lição atual.

Variáveis do worker: `GENERATION_WORKER_ENABLED`,
`GENERATION_WORKER_POLL_SECONDS`, `GENERATION_TIMEOUT_SECONDS`,
`GENERATION_LESSON_MAX_TOKENS`, `GENERATION_LESSON_ATTEMPTS`,
`GENERATION_REQUEST_RETRIES`, `GENERATION_RETRY_BASE_SECONDS`,
`GENERATION_RETRY_MAX_SECONDS`, `GENERATION_MAX_CONSECUTIVE_FAILURES`,
`GENERATION_STALE_MINUTES` e `GENERATION_STARTUP_GRACE_SECONDS`.

### Chave mestra e reinício do container

`APP_SECRET_KEY` cifra as chaves de provedor que cada usuário salva. Em
desenvolvimento, se a variável não existir, a chave é gerada e gravada em
`SECRET_KEY_FILE` (padrão `data/storage/app_secret_key`, dentro do volume
`api_storage`) — assim o container pode reiniciar sem invalidar as credenciais
já salvas nem derrubar as sessões. Fora do ambiente de desenvolvimento a chave
tem de vir do ambiente: `openssl rand -hex 32`.

Os sete níveis (`ZERO`, A1–C2) têm o mesmo volume: 20 lições × 12 exercícios,
sempre com Fala, Escuta, Escrita e Testes na proporção do nível. O `ZERO`
("Não sei nada!") cobre alfabeto e sons, números de 0 a 9999 (unidade, dezena,
centena, milhar), palavras isoladas e frases curtas como "Bom dia" e "Qual é o
seu nome?". De A1 a C2, o blueprint define a progressão e o modelo preenche os
exercícios.

O validador barra: contagem errada por habilidade, tipo incompatível com a
habilidade, alternativas sem a resposta correta, falta de `audio_text` em
Escuta/Fala, payload incompleto de `sentence_tiles`, `matching`, `dictation` e
`read_aloud`, enunciados repetidos, resposta acima do limite de palavras do
nível e, no modo currículo, exercício sem `source_ref`.


### Onboarding (6 ou 7 passos)

Na primeira entrada, o usuário passa por: (1) idioma da interface — `pt-BR` ou
`en-US`; (2) **idiomas que quer estudar** — inglês, chinês, espanhol, italiano,
francês, japonês e português brasileiro; (3) **provedores e modelos** — para cada
papel (`texto`, `fala → texto`, `texto → fala`, `imagem`) o usuário escolhe o
provedor principal, o modelo, a chave (quando o provedor exige) e, se quiser,
fallbacks; (4) **nível unitário** — "não sei nada!" (`ZERO`), `A1`, `A2`, `B1`,
`B2`, `C1` ou `C2`; (5) **origem do programa** — temas clássicos do idioma
(blueprint do nível) ou currículo do usuário; (6) importação do currículo, que
só aparece no segundo caso: arquivo, texto colado ou URL, com prévia editável do
outline; (7) meta diária e resumo. Tudo é gravado no MySQL e devolvido em
`GET /me/export`; os programas e o material importado também entram na
exportação e são apagados com a conta.

Ao abrir o onboarding com uma conta já configurada ("Editar configuração"), a
tela carrega `GET /me`, `GET /me/programs` e o currículo do programa ativo antes
de liberar o avanço — idiomas, nível, modo, meta e outline voltam preenchidos.
As rotas e as chaves vêm de `GET /me/providers`.

O passo 3 grava duas coisas diferentes:

- **chaves** (`provider_keys`) — uma por provedor, cifrada com Fernet; nunca
  volta para o navegador;
- **rotas** (`model_routes`) — por papel, na ordem escolhida: a primeira é o
  principal e as seguintes são os fallbacks.

Payload:

```json
{
  "provider_keys": [{ "provider": "openai", "api_key": "sk-..." }],
  "model_routes": {
    "routes": {
      "text": [{ "provider": "openai", "model": "gpt-4.1-mini" }],
      "stt":  [{ "provider": "groq", "model": "whisper-large-v3" }],
      "tts":  [{ "provider": "openai", "model": "gpt-4o-mini-tts", "voice": "nova" }],
      "image": []
    }
  }
}
```

O formato antigo (`inference_credentials`) ainda é aceito e convertido em rotas
de texto.

### Identidade e multiusuário

- `POST /auth/login`, `POST /auth/refresh`, `POST /auth/logout`, `POST /auth/register`
- `POST /auth/register-public` — cadastro aberto (nome, e-mail e senha)
- `GET /me`, `PATCH /me`, `POST /me/password`, `GET /me/export`, `DELETE /me`
- `POST /me/onboarding` — idioma da interface, idiomas estudados, nível unitário,
  origem do programa (currículo ou temas), meta diária, chaves dos provedores
  (`provider_keys`) e rotas por papel (`model_routes`). Devolve `program_ids` e
  `active_program_id`; as faixas antigas (`level_band`) continuam aceitas
- `POST /me/curriculum/file`, `/text` e `/url` — importam o material e devolvem
  o outline extraído (com `warnings` e `outline_source`)
- `GET /me/curriculum`, `GET/PATCH/DELETE /me/curriculum/{id}` — lista, lê,
  edita a prévia e remove o material
- `GET /me/programs`, `GET /me/programs/{id}`, `POST .../retry` e `POST
  .../cancel` — acompanham e controlam a geração
- `GET /members`, `POST /invites`, `GET /invites`, `DELETE /invites/{id}` (só owner)

AccessToken JWT curto (15 min) e refresh opaco (30 dias), ambos em cookies
`httpOnly` + `SameSite=Lax` + `Secure` fora do dev. O refresh é **rotacionado** a
cada uso e revogado no logout. Trocar a senha encerra todas as sessões.

A senha tem **mínimo de 12 caracteres** (validado no front e no back). O
cadastro aberto (`/cadastro` → `POST /auth/register-public`) cria a conta e já
inicia a sessão; o fluxo por convite continua existindo em `/convite/{token}`.

O front encaminha `/api/*` para a API (`next.config.mjs`), então o navegador
fala sempre com a mesma origem — sem CORS e sem token em `localStorage`.

### Idiomas

A aplicação tem **dois eixos independentes**:

- `ui_language` — idioma da interface (textos, instruções, glossas, feedback).
  Nasce em `pt-BR`, oferece `en-US` e aceita qualquer código BCP-47 adicionado
  depois. Fallback técnico: sempre `pt-BR`.
- `target_language` — idioma estudado, escolhido no onboarding. Hoje o produto
  atende **sete idiomas**: português brasileiro, inglês, chinês, espanhol,
  francês, italiano e japonês. A frase avaliada permanece nesse idioma.
- `study_languages` — lista de idiomas que o usuário quer estudar (multi-seleção
  no onboarding com os mesmos sete idiomas, ajustável depois em `/idiomas`).
  `target_language` guarda o primeiro da lista e é o idioma ativo; a trilha e os
  baralhos só aceitam idiomas dessa lista.
- `level` — nível unitário: `ZERO` ("não sei nada!"), `A1`, `A2`, `B1`, `B2`,
  `C1` ou `C2`. A migração `0011` faz o backfill das faixas antigas
  (`A1_A2 → A1`, `B1_B2 → B1`, `C1_C2 → C1`, `NONE → ZERO`). O campo
  `level_band` continua no banco apenas como legado e é derivado do nível.
- `program_source` / `program_topics` — como o programa foi montado: `topics`
  (temas padrão selecionados) ou `curriculum` (currículo importado). A API usa
  `program_mode` (`standard` ou `curriculum`) e mantém os valores antigos por
  compatibilidade. No modo currículo, os temas passam a ser os títulos das
  unidades aprovadas no outline.
- **Programa personalizado** — a migração `0011` cria `learning_programs`,
  `curriculum_documents`, `generation_jobs` e `user_exercise_attempts`.
  Unidades geradas apontam para o programa e para o dono
  (`units.program_id` / `units.owner_user_id`); exercícios ganharam
  `skill` (`speaking`, `listening`, `writing`, `testing`), `payload`,
  `audio_text`, `explanation` e `source_ref`. O onboarding já cria o programa e
  o job; a geração em background é a próxima etapa. A migração `0012` adiciona
  `generation_jobs.last_provider` / `last_model`, preenchidos pelo worker a cada
  lição aceita, para o painel mostrar o provedor que respondeu de fato.
- `inference_provider` / `inference_fallbacks` — legado: refletem as rotas de
  texto (principal + fallbacks). A fonte da verdade agora é a tabela
  `provider_routes`; os tokens continuam cifrados em `provider_credentials`.

Se as bases forem iguais (ex.: interface `en-US` estudando `en-GB`), o exercício
é **monolingual** — sem tradução, foco em leitura, gramática e pronúncia.

Para adicionar um idioma à interface, crie `lib/i18n/locales/<locale>.ts` com as
mesmas chaves de `pt-BR.ts` e registre-o em `AVAILABLE_LOCALES` (`lib/i18n/index.ts`).
A copy da landing, dos mockups e de `/privacy` vive no bloco `landing.*` dos
dicionários: os componentes guardam só chaves (`TranslationKey`) nos arrays do
topo e chamam `t()` do `useI18n()`. Frases de exemplo continuam no idioma
estudado — só nomes de idioma, glossas e instruções são traduzidos. Títulos com
destaque laranja usam o trio `titlePre`/`titleHl`/`titlePost`, e números/datas
seguem o `dictionaryLocale` via `Intl`/`toLocaleString`.

### Front em container

```bash
docker compose --profile web up -d --build   # http://localhost:3110
```

> ⚠️ **Não rode `npm run build` com o `npm run dev` ativo.** Os dois escrevem em
> `.next` e o build apaga o CSS do dev (o site carrega sem estilo). Se acontecer:
> pare o dev, `rm -rf .next`, `npm run dev`, `Ctrl+Shift+R`.

### Entrevistas com IA (`/entrevistas`)

A entrevista usa o **mascote** como entrevistador (sem avatar fotorrealista) e
acontece por turnos falados: a fala do entrevistador vem do TTS configurado
(cadeia `tts`, com cache em disco por rota+idioma+texto e fallback para a voz
do navegador) e a resposta do aluno é transcrita pelo `useRecorder` (STT do
provedor ou reconhecimento do navegador), com opção de digitar.

- **Etapas guiadas (0 e 1)** são determinísticas: nada de LLM por turno. O
  roteiro de cada idioma estudado (pt, en, es, fr, it, ja, zh) fica em
  `api/app/interviews/scripts.py` — saudação, como está, nome, despedida
  (etapa 0) e apresentação pessoal (etapa 1). A tradução na língua da interface
  aparece como dica opcional. Resposta errada gera uma linha de reparo uma vez
  e depois o roteiro avança (não trava).
- **Cobertura do que já foi aprendido:** `GET /interviews/meta` devolve quantos
  itens o aluno já acertou/revisou no idioma estudado, uma amostra, lições
  concluídas e o estado das etapas. A etapa 0 está sempre aberta; a 1 abre com
  15 itens aprendidos, 1 lição concluída ou nível B1+.
- **Relatório determinístico:** nota 0–100 (participação 30, compreensão 40,
  fluência 15 por palavras/minuto se houver duração, vocabulário 15 pelas
  expressões-alvo usadas), dimensões, turnos, transcrição e lista de
  expressões usadas/para revisar. Fica em `interview_sessions.report`.
- **XP e streak:** concluir o roteiro inteiro paga **40 XP** (+ liga e
  conversa) e conta o dia na sequência; repetir a mesma etapa/idioma não paga
  de novo. Encerrar no meio guarda o relatório parcial sem XP; encerrar sem
  nenhuma resposta marca a sessão como `abandoned`.
- **Currículo profissional (CV):** entidade separada do material de estudo
  (`resumes`, um ativo por vez). Aceita upload (PDF/DOCX/TXT/MD, leitores
  reaproveitados de `generation/curriculum.py`) ou texto colado; o perfil é
  estruturado pelo provedor de texto (com extrator heurístico de reserva) e
  pode ser editado.
- **Etapas generativas (2, 3 e 4):** o roteiro é gerado **uma única vez** no
  início da entrevista pelo provedor de texto do próprio usuário
  (`api/app/interviews/generative.py`), em JSON validado (abertura + até 4
  perguntas + despedida), e fica guardado em `interview_sessions.script` — os
  turnos não fazem nova chamada ao LLM. A **etapa 2 (por currículo)** usa o CV
  ativo e o vocabulário já aprendido; a **etapa 3 (para uma vaga)** exige o CV
  e uma descrição de vaga com pelo menos 30 caracteres, ligando o perfil aos
  requisitos; a **etapa 4 (aberta)** conversa sem CV e abre com a etapa 1 (15
  itens, 1 lição ou B1+). A tradução para a língua da interface vem no próprio
  JSON (com fallback local para a despedida). Sem provedor, resposta inválida
  ou menos de 3 falas, a rota responde 503 com mensagem clara e não cria
  sessão. O relatório é determinístico (participação, compreensão por
  completude das respostas, fluência por palavras/minuto e vocabulário por
  expressões aprendidas), sem chamada extra ao modelo, e cada etapa paga 40 XP
  só na primeira conclusão completa por idioma.
- **Modo contínuo (full-duplex):** com "Mãos livres (contínuo)" ligado, a
  conversa anda sozinha: quando a fala da IA termina, a escuta abre depois de
  350 ms, o silêncio de ~1,2 s encerra a resposta, o turno é enviado e o ciclo
  recomeça até o relatório — sem precisar tocar no microfone. Durante a fala
  da IA o microfone é vigiado por RMS (com cancelamento de eco, tolerância de
  350 ms e ~100 ms de fala sustentada); falar por cima **interrompe o TTS**
  (barge-in) e já abre a escuta, mostrando um aviso de interrupção. No
  fallback de voz do navegador, o texto provisório aparece em tempo real
  (`interim`, com `continuous`/`interimResults` no `useRecorder`). Com a
  gravação em vídeo ativa o analisador usa o próprio stream da câmera; sem
  vídeo, um stream de áudio avulso é aberto sob demanda. O botão manual
  continua funcionando e encerrar/descartar cancela a escuta em andamento.
- **Streaming da fala (SSE):** `POST /interviews/{id}/turn/stream` processa e
  grava o turno uma única vez e devolve `event: turn` (texto, sessão e
  relatório, quando for o fim) seguido de `event: audio` por frase — a fala é
  dividida por `split_sentences` e sintetizada frase a frase com o cache de
  TTS — até `event: done`. O front (`media.speakChunks`) toca os blocos em
  sequência e começa a falar antes da última frase ficar pronta, mixando o
  áudio na gravação como antes; interrupção, encerrar ou sair cancela o
  stream e a fila. Sem áudio do provedor, cai na voz do navegador; se o stream
  falhar antes de aceitar o turno, o front usa o endpoint `/turn` tradicional.
- **Gravação em vídeo (480p/15 fps):** com a opção ligada (padrão), o navegador
  abre câmera + microfone e grava a chamada em WebM/MP4 via `MediaRecorder`
  (`components/interviews/useInterviewMedia.ts`). A voz do entrevistador (TTS
  decodificado) é mixada no áudio gravado com Web Audio
  (`MediaStreamAudioDestinationNode`), junto com o microfone; a fala de
  encerramento entra antes de parar a gravação. Sem permissão de câmera, a
  entrevista continua só com voz e avisa na tela. O upload é **em partes**
  (`POST /interviews/{id}/recording` → `PUT .../chunk?offset=N` →
  `POST .../complete`), com progresso no relatório, botão de reenvio/descartar
  e SHA-256 calculado no servidor. O arquivo final fica em
  `data/storage/interviews/recordings/{user}/{session}/` (volume da API) e os
  metadados em `interview_recordings`. O player usa `GET .../recording` com
  streaming autenticado e suporte a `Range` (206), preservado para vídeo
  arrastar/avançar. **Cotas:** 1 GB por usuário e 10 GB no servidor, sem
  retenção automática; a lotação responde 413 e aparece no lobby/relatório.
  **Apagar a gravação apaga a entrevista inteira** (relatório, transcrição e
  turnos), conforme a decisão do produto; apagar a entrevista ou a conta remove
  os arquivos do disco.
- **Painel de vídeos (aba "Vídeos" em `/entrevistas`):** lista todas as
  gravações prontas do usuário com etapa, idioma, data, nota, duração,
  resolução e **tamanho do arquivo**; permite assistir no próprio painel
  (player com `Range`), abrir o relatório da entrevista e apagar a gravação
  (com a entrevista inteira, após confirmação). O topo mostra a cota do usuário
  e, para o `owner`, o uso total do servidor e o botão de limpeza.
  `GET /interviews/recordings` devolve só gravações `ready` do próprio usuário
  (isolamento entre contas). `GET /interviews/meta` ganhou `recording_count`,
  `storage_used_bytes`/`storage_limit_bytes` e, apenas para o owner,
  `server_used_bytes`/`server_limit_bytes`.
- **Limpeza e manutenção:** `POST /interviews/recordings/cleanup` (owner)
  marca envios `uploading` parados há mais de 24h como `failed`, remove os
  parciais; converte em `failed` registros `ready` cujo arquivo sumiu do disco;
  e apaga arquivos órfãos (fora de qualquer gravação ativa) com mais de 24h,
  além de diretórios vazios. O worker `api/app/interviews/cleanup.py` repete
  essa limpeza a cada 6h dentro da API (desligado no ambiente de teste), e a
  ação devolve quantos arquivos saíram e quantos bytes foram liberados.
- **Testes E2E (`e2e/interviews.spec.ts`):** cobrem o lobby (abas, cotas,
  vídeo opcional), a etapa 0 respondida por digitação (cada turno pelo
  endpoint SSE `/turn/stream` com `text/event-stream`), relatório com nota,
  dimensões e transcrição salva no histórico, e o modo contínuo (mãos livres)
  com encerramento sem respostas. O modo digitado continua ativo entre turnos
  (não precisa clicar em "Prefiro digitar" de novo a cada resposta).
- **Rotas:** `GET/POST /resumes`, `PATCH/DELETE /resumes/{id}`,
  `POST /resumes/{id}/activate`, `GET /interviews/meta`, `POST/GET /interviews`
  (`POST` aceita `stage` 0–4 e `job_description` na etapa 3; `GET /interviews/{id}`
  devolve `question_count`),
  `GET/DELETE /interviews/{id}`, `POST /interviews/{id}/turn`,
  `POST /interviews/{id}/turn/stream` (SSE), `POST /interviews/{id}/repeat`,
  `POST /interviews/{id}/end`,
  `POST /interviews/{id}/recording`, `PUT /interviews/{id}/recording/chunk`,
  `POST /interviews/{id}/recording/complete`,
  `GET/DELETE /interviews/{id}/recording`, `GET /interviews/recordings` e
  `POST /interviews/recordings/cleanup`. Exportação e exclusão de conta
  incluem currículos, entrevistas, turnos e metadados das gravações (sem o
  binário do vídeo), e apagam os arquivos do usuário.
- **Tabelas (migração `0022`):** `resumes`, `interview_sessions`,
  `interview_turns`, `interview_recordings` (a mesma migração já traz os campos
  de upload, tamanho, duração, dimensões, hash e status da gravação; as fases 2
  e 3 não precisaram de migração nova).

### Verificações

```bash
npx tsc --noEmit                      # front
cd api && uv run pytest -q            # backend (319 testes)
cd api && uv run ruff check . && uv run mypy app
npx playwright test                   # E2E (front :3000 + API :8010)
```

### Performance medida (Lighthouse 12)

Produção (`next build` + `next start`), mobile com throttling padrão do
Lighthouse e desktop no preset `--preset=desktop`:

| Página | Score | LCP | CLS | TBT |
|---|---|---|---|---|
| `/` mobile | 98 | 2,3 s | 0 | 10 ms |
| `/login` mobile | 96 | 2,2 s | 0,005 | 0 ms |
| `/app` mobile | 96 | 2,4 s | 0,002 | 0 ms |
| `/app` desktop | 100 | 0,7 s | 0 | 0 ms |

INP não é medido em laboratório; em campo ele vem do analytics opt-in.

### Bundle e lazy loading

A landing saiu de **214 kB para 165 kB** de First Load JS (rota: 63,1 kB →
13,8 kB; JS inicial sem gzip: 647 kB → 535 kB), sem tirar nada do HTML:

- `Scrolly`, `Bento` e `CtaStats` entram por `next/dynamic` **com SSR ligado** —
  o conteúdo continua no HTML, só o JS é dividido em chunks.
- **GSAP/ScrollTrigger (~116 kB sem gzip) não está mais no carregamento
  inicial**: `Scrolly`, `Hero` (morph do blob) e `CtaStats` (count-up) importam
  `@/lib/gsap` por `import()` dentro do efeito.
- `LenisProvider` carrega `lenis` + GSAP sob demanda, só sem
  `prefers-reduced-motion`. O singleton de `lib/lenis.ts` continua síncrono.
- `web-vitals` só é baixado depois do opt-in de analytics.

Regra para não regredir: **nenhum componente da landing pode importar
`@/lib/gsap` estaticamente** — um import estático recoloca a biblioteca no
chunk inicial, mesmo com `next/dynamic` (o Next faz preload dos chunks de
componentes renderizados no servidor).

### Analytics opcional (LGPD)

O padrão é **não coletar nada**. O banner de consentimento pergunta uma vez e
guarda a decisão em `localStorage` (`tt_analytics_consent_v1`). Só com o aceite
o navegador carrega a biblioteca [web-vitals](https://github.com/GoogleChrome/web-vitals)
(~2 KB, importada sob demanda) e envia LCP, INP, CLS, FCP e TTFB para
`POST /analytics/vitals`.

O que a tabela `web_vitals` guarda: métrica, valor, classificação e rota
normalizada (ids viram `:id`, query string descartada). O que **não** guarda:
usuário, IP, cookie ou user-agent. O resumo agregado fica em
`GET /analytics/vitals/summary`, restrito ao `owner`.

A recusa também é definitiva até você mudar de ideia: o banner não volta a
incomodar e nenhum pacote de medição é baixado. Para revisar, use
**Preferências de privacidade** no menu da conta ou a página `/privacy`.

O E2E usa o usuário criado por `scripts/seed-player-teste.py`
(`player-teste@example.com` / `senha-forte-de-teste`); dá para trocar com
`E2E_EMAIL`/`E2E_PASSWORD` e apontar outro host com `E2E_BASE_URL`.

Antes da suíte, `e2e/global-setup.ts` roda o seed **dentro do container da API**
(`docker compose exec api python`) para recriar a unidade de teste e apagar as
tentativas antigas — sem isso o player abriria na tela de conclusão. Para usar
um seed feito à mão, rode com `E2E_SEED=0`.

Cobre:

| Spec | O que valida |
|---|---|
| `e2e/app.spec.ts` | landing em 390px e em inglês, `/privacy`, proteção de rota, login, home, as quatro telas de prática, revisão de `/cartas` e overflow horizontal |
| `e2e/onboarding.spec.ts` | cadastro público, wizard completo com Ollama Local (sem chave), redirect para `/app` e configuração persistida em `/me`; apaga a conta no fim |
| `e2e/lesson.spec.ts` | responde a trilha de escuta com a pontuação determinística, confere feedback, XP, conclusão da habilidade e persistência na home |
| `e2e/analytics.spec.ts` | banner de consentimento, recusa lembrada, aceite liberando a medição e revisão da preferência em `/privacy` |

Validação manual com a API rodando (`:8010`) e o front em `:3000`:

```bash
cd api && PYTHONPATH=. uv run python scripts/e2e_imagem.py   # fluxo HTTP do papel imagem
node scripts/validar-fase-c.js                              # browser: papéis, imagem e overflow 390/1440
```

### Espaço em disco

A imagem da API tem **466 MB**. Manter isso é uma tarefa contínua: um
`docker compose build` deixa a imagem anterior sem tag, e a BuildKit guarda as
camadas liberadas no cache de build.

```bash
./scripts/limpar-docker.sh            # imagens sem tag + cache de build
./scripts/limpar-docker.sh --volumes  # também os volumes sem container
```

O script só remove o que nenhum container referencia: containers de pé, suas
imagens e seus volumes ficam intactos.

Dois detalhes do `api/Dockerfile` mantêm a imagem pequena e **não devem ser
desfeitos**:

- o usuário da imagem é criado **antes** dos `COPY`, e cada arquivo entra com
  `--chown=appuser:appuser`. Um `chown -R /app` depois do `uv sync` copiaria o
  venv inteiro para uma camada nova e dobrava o tamanho da imagem;
- `torch` e `sentence-transformers` são um **extra opcional**
  (`uv sync --extra qdrant`), não dependência de runtime. Eles pesam ~5 GB
  (torch + CUDA + triton); o índice é opcional e o `app/qdrant` importa o
  embedder só quando o worker ou a busca rodam, com mensagem clara quando o
  extra falta.

O venv local (`api/.venv`) fica em ~390 MB pelo mesmo motivo.

## Estrutura

```
app/
  (marketing)/    landing
  (auth)/         login, cadastro e convite
  (app)/          onboarding, /app e /providers (a área autenticada usa (learn)/ com /app, /sua-trilha, /idiomas etc.)
  layout.tsx      locale vindo do cookie + LocaleProvider
middleware.ts     portão de UX para /app, /onboarding, /sua-trilha, /idiomas e /providers
components/       landing, formulários, LocaleSwitcher, wizard, Provider/CurriculumPanel,
                  ProviderSelect (combobox), ModelRoutesPanel (papéis), banner de
                  analytics/privacidade e ícones
lib/i18n/         dicionários pt-BR/en-US e resolução com fallback
lib/api.ts        fetch same-origin com refresh automático
lib/analytics.ts  consentimento (localStorage) e envio anônimo de Web Vitals
api/
  app/analytics/  ingestão anônima de Web Vitals e resumo p75 (owner)
  app/auth/       login, refresh, logout, convites, cookies e dependências
  app/users/      perfil, onboarding, membros, convites, export e exclusão
  app/i18n.py     normalização BCP-47, cobertura de idiomas e modo monolingual/bilingual
  app/providers/  catálogo, rotas por papel, criptografia de chave, fallback BYOK
                  e motor de voz local (kokoro.py)
  app/content/    seed versionado, esquemas e rotas de trilha/decks
  app/generation/ blueprints por nível, prompts, validador, importação de
                  currículo, programas, rotas e worker de geração
  app/media/      cache de imagens em disco e rota pública /media/images
  app/tutor/      chat, correção, TTS/STT com cadeia BYOK e fallback
  app/grading/    correção híbrida dos exercícios e cache de vereditos
  app/interviews/ roteiros guiados, motor da entrevista, TTS com cache, CV,
                  gravações em vídeo (upload em partes, cota, streaming Range)
                  e worker de limpeza de parciais/órfãos
  app/models/     usuário, sessão, convite, credencial, rota, conteúdo,
                  programa/currículo/jobs/tentativas (UUIDv7 em BINARY(16))
  app/security/   Argon2id, JWT/refresh, limite de tentativas e Fernet
  alembic/        0001 identidade · 0002 idiomas · 0003 BYOK · 0004 conteúdo ·
                  0005 gamificação · 0006 decks/outbox · 0007 onboarding v2 ·
                  0008 escolha de provedor de inferência · 0009 rotas por papel ·
                  0010 imagens nos exercícios · 0011 programa personalizado
                  (nível unitário, currículo, jobs e tentativas) ·
                  0012 último provedor/modelo usado na geração ·
                  0013 contadores diários + meta de XP ·
                  0014 web vitals anônimos ·
                  0015 cartas de baralhos próprios + SRS ·
                  0016 Azure Speech no catálogo de provedores ·
                  0017 caderno de erros do aluno ·
                  0018 inbox de notificações ·
                  0019 certificados por idioma e nível ·
                  0020 inscrições Web Push + marca de push enviado ·
                  0021 correção híbrida + cache de vereditos ·
                  0022 entrevistas com IA + currículo profissional + gravações
  tests/          319 testes, incluindo isolamento entre usuários
  scripts/        e2e_imagem.py (fluxo HTTP do papel `image`)
docs/             produto, arquitetura, referências, catálogo de efeitos
public/           mascote, service worker (`sw.js`) e pacote estático de imagens dos exercícios
scripts/          validação no browser (papéis, exercício de imagem, overflow)
e2e/              Playwright: landing, login, home, práticas, cartas,
                  onboarding, lição, entrevistas (streaming/relatório/mãos
                  livres) e consentimento de analytics
playwright.config.ts  runner E2E (baseURL, trace, chromium, global setup)
docker-compose.yml
web.Dockerfile
models/kokoro/    modelo de voz local (baixado, fora do Git)
```

## Provedores de IA (BYOK)

Cada membro cadastra **a própria** chave em `/providers` (e no onboarding). Ela é
cifrada em repouso com Fernet (chave derivada de `APP_SECRET_KEY`) e
descriptografada só no momento da chamada, no servidor. A API devolve apenas
`key_hint` (`sk-…a1b2`) e metadados: nem a chave, nem o cifrado aparecem em
resposta, log, exportação ou mensagem de erro.

### Credencial ≠ rota

| Conceito | Onde vive | Exemplo |
|---|---|---|
| **Credencial** | `provider_credentials` (uma por provedor) | chave cifrada, URL, `key_hint` |
| **Rota** | `provider_routes` (por papel) | `texto: [OpenAI/gpt-4.1-mini, Groq/llama-3.3-70b]` |

Papéis: `text` (gerar e corrigir), `stt` (fala → texto), `tts` (texto → fala) e
`image` (geração de imagem). Em cada papel a primeira rota é o principal e as
seguintes são os fallbacks; o mesmo provedor pode usar modelos diferentes em
papéis diferentes (texto e TTS, por exemplo).

Provedores disponíveis:

| Slug | Chave | Transporte | Uso |
|---|---|---|---|
| `anthropic` | sim | API própria (`/v1/messages`) | chat/stream |
| `groq` | sim | OpenAI-compatible | chat/stream/correção, STT |
| `kokoro` | não | motor local (ONNX) | TTS — voz das lições |
| `nvidia` | sim | OpenAI-compatible (NIM) | chat/stream/correção, visão, embeddings |
| `ollama_cloud` | sim | OpenAI-compatible | chat/stream/correção |
| `ollama` (Ollama Local) | não | OpenAI-compatible local | chat/stream/correção, embeddings |
| `openai` | sim | OpenAI-compatible | chat/stream/correção, visão, embeddings, TTS, STT, **imagem** |
| `openrouter` | sim | OpenAI-compatible | chat/stream/correção, visão |

O seletor da tela mostra os provedores **em ordem alfabética**, com o ícone à
esquerda do nome. Provedores sem a capacidade do papel aparecem desabilitados com
o motivo.

Endpoints (todos exigem sessão e filtram por `user_id`):

| Rota | O que faz |
|---|---|
| `GET /me/providers` | credenciais + catálogo + rotas por papel + `local_tts_available` |
| `PUT /me/providers/routes` | substitui todas as rotas (`{ "routes": { "text": [...] } }`) |
| `POST /me/providers` | cadastra (uma credencial por provedor) |
| `PATCH /me/providers/{provider}` | troca chave/modelo/URL ou ativa/desativa |
| `DELETE /me/providers/{provider}` | remove a credencial e as rotas que a usavam |
| `POST /me/providers/{provider}/test?task=text\|stt\|tts\|image` | testa o papel pedido; no `tts` devolve o áudio (`audio_base64`) e no `image` a imagem (`image_base64`) |
| `GET /me/providers/route?task=text&language=ja-JP` | mostra a cadeia planejada para a tarefa, sem chaves |

A resolução (`resolve_chain`) filtra por papel, por capacidade, por idioma
coberto (no TTS/STT) e pelo modo offline: `OFFLINE_MODE=1` remove os provedores em
nuvem e deixa somente os locais; `OLLAMA_BASE_URL` define o endpoint do Ollama
local (o sufixo `/v1` é acrescentado se faltar). Sem rota configurada, o sistema
usa a escolha antiga do usuário (compatibilidade com contas criadas antes da
migration `0009`).

> Em **dev**, se `APP_SECRET_KEY` não vier do ambiente, a chave é gerada e
> gravada em `SECRET_KEY_FILE` (padrão `data/storage/app_secret_key`, dentro do
> volume do Docker): reiniciar a API não torna as chaves salvas ilegíveis nem
> derruba as sessões. Em produção a chave tem de vir do ambiente e ser estável.
> Trocar a chave mestra invalida as credenciais.

### Papel `image` — imagens dos exercícios

O quarto papel gera as figuras dos exercícios de vocabulário (tipo
`image_naming`). Hoje **só o OpenAI** tem a capacidade (`gpt-image-1`): o modelo
sugerido vem do catálogo (`role_models`) e pode ser trocado na tela.

- O prompt é o do conteúdo oficial (`exercise.image_prompt`) e sempre recebe o
  sufixo de estilo do produto — objeto único, fundo branco, **sem pessoas, sem
  texto e sem logo**. Nenhum dado do usuário entra na imagem.
- O resultado é guardado em disco: `data/storage/media/images/<hash>.<ext>`,
  onde o hash é `sha256(prompt|size|model)` — o mesmo prompt pede a imagem uma
  vez só, para todo mundo. O cache tem limite de tamanho (`IMAGE_CACHE_MAX_MB`)
  e as imagens mais antigas são apagadas quando passa.
- `GET /exercises/{id}/image` gera sob demanda e devolve os bytes;
  `GET /media/images/{hash}` serve o arquivo do cache (público e imutável).
- Sem provedor de imagem, o exercício usa o **pacote estático** de reserva
  (`public/images/exercises/`) e, se nem isso existir, o exercício é omitido da
  lição — a lição nunca fica quebrada.

| Variável | Padrão | Para quê |
|---|---|---|
| `MEDIA_DIR` | `data/storage/media` | pasta do cache de mídia (`/app/data/storage/media` no Docker) |
| `IMAGE_SIZE` | `1024x1024` | tamanho pedido ao gerador |
| `IMAGE_CACHE_MAX_MB` | `512` | limite do cache de imagens |

> **Custo:** gerar imagem custa dinheiro no provedor. A tela `/providers`
> avisa isso no papel "Imagem" e o botão *Testar* mostra a amostra gerada.

### Tutor de IA (Fase 4)

A chave nunca sai do servidor: a cadeia BYOK é resolvida e chamada aqui.
Em caso de falha de todos os provedores, devolvemos status/aviso para a UI.

Endpoints (exigem sessão):

| Rota | O que faz |
|---|---|
| `POST /tutor/chat` | chat livre com tutor (task: chat/feedback/correction) |
| `POST /tutor/correct` | corrige resposta do aluno vs esperada (JSON `{correct, feedback}`) |
| `POST /tutor/tts` | síntese de fala → base64 audio |
| `POST /tutor/stt` | transcrição de áudio (base64) |
| `POST /tutor/stt/upload` | transcrição via upload multipart |
| `POST /tutor/score/pronunciation` | nota da pronúncia palavra a palavra: 0–100 por palavra, sílabas e IPA (espeak-ng) |
| `POST /tutor/score/text` | comparação de texto (ignora acentos, pontuação e caixa) |

O player de lição (`/lesson/{id}`) consome essas rotas para exercícios de
fala, escuta, escrita e testes, com fallback automático entre provedores.

### Gamificação (Fase 5)

XP, streak, SRS, selos, ligas semanais e missões diárias.

Endpoints (exigem sessão):

| Rota | O que faz |
|---|---|
| `GET /gamification` | resumo completo (XP, level, streak, badges, liga, missões) |
| `GET /gamification/streak` | histórico de streak (últimos N dias) |
| `GET /gamification/badges` | selos conquistados |
| `GET /gamification/srs/due` | itens vencidos para revisão (SRS) |
| `POST /gamification/srs/review` | registra revisão de item (qualidade 0-5) |
| `GET /gamification/missions` | missões do dia |
| `GET /gamification/league/current` | status da liga semanal atual |
| `GET /gamification/league/history` | histórico de ligas |
| `GET /gamification/leaderboard` | ranking da liga (top 50) |

Selos: `first_lesson`, `first_deck`, `streak_7/30/100`, `conversations_1/25/50`, `week_league_win`.
SRS usa algoritmo SM-2 simplificado. Liga semanal: Bronze → Silver → Gold → Diamond, com promoção/rebaixamento automático.

### Qdrant — índice vetorial (Fase 11)

MySQL é a fonte da verdade; Qdrant é índice derivado e reconstruível.

MySQL é a fonte da verdade; Qdrant é índice derivado e reconstruível
(`api/app/qdrant/`):

- `embed.py` — embeddings **híbridos** (BGE-M3, 1024 dims) com vetor denso + esparso;
- `sync.py` — worker contínuo do `content_outbox`, upsert de itens/decks, deletes e
  `reindex_all` **blue/green** (popula coleção nova e troca o alias `content_current`);
- `search.py` — busca híbrida com fusão RRF e filtros por idioma, nível, baralho e dono;
- `router.py` — `POST /search` (autenticado) e `POST /search/reindex` (owner);
- `api/app/tutor/grounding.py` — injeta itens da trilha no contexto do tutor, com
  timeout e degradação silenciosa.

> O embedder usa `torch` e `sentence-transformers`, que são **extra opcional**
> (`uv sync --extra qdrant`). Sem o extra, o app funciona normalmente: o worker
> só registra o erro no evento e tenta de novo, e o grounding é desligado.
> Ligue o worker com `QDRANT_ENABLED=1` (`QDRANT_URL` aponta para o serviço).

Coleção: `content_v1_bge_m3` (BGE-M3, 1024 dims, cosine) exposta pelo alias
`content_current`. Payload indexado: `target_language`, `language`, `level`,
`item_type`, `item_id`, `deck_id`, `user_id`, `owner_user_id`.

## Documentos

| Arquivo | Conteúdo |
|---|---|
| `AGENTS.md` | contexto, convenções e armadilhas do projeto |
| `docs/plano-telas-e-recursos.md` | telas, recursos e priorização do produto |
| `docs/arquitetura-e-tecnologias.md` | stack, serviços, MySQL, Qdrant, provedores e riscos |
| `docs/referencias-engenharia-ia.md` | o que aproveitar dos projetos de estudo |
| `docs/prompt-landing-page-efeitos-premium.md` | catálogo de efeitos (laboratório `/lab`) |

## Segurança e privacidade

Leia o [`SECURITY.md`](./SECURITY.md) e a página `/privacy`. Em resumo: nenhum
segredo no repositório, chaves criptografadas em repouso, áudio descartado por
padrão, **sem telemetria por padrão** (Web Vitals só com opt-in explícito e sem
dados pessoais) e verificação de segredos no CI.

## Próximos passos (TODO / Fases 9+)

| Fase | Item | Status | Prioridade |
|------|------|--------|------------|
| 9 | **Performance & Core Web Vitals** | 🟨 parcial: metas de lab atingidas | P0 |
| 9 | Bundle/lazy loading da landing | ✅ 214 → 165 kB de First Load JS; GSAP e Lenis fora do inicial | P1 |
| 9 | LCP < 2.5s, CLS < 0.1, INP < 200ms | ✅ LCP 2,3–2,4s; CLS ≤0,005; TBT 0 (lab); INP em campo no analytics opt-in | P0 |
| 9 | Bundle optimization, lazy loading, caching | 🟨 parcial: mascote WebP (279→33 KB), cache de assets, home SSR | P1 |
| 9 | **Analytics opt-in** (LGPD-compliant) | ✅ banner, web-vitals sob demanda, `/analytics/vitals` anônimo e `/privacy` | P1 |
| 9 | **Testes E2E** (Playwright/Cypress) fluxos críticos | ✅ landing, login, home, práticas, cartas, onboarding e lição | P0 |
| 9 | Login → onboarding → lição → progresso → gamificação | ✅ coberto por `e2e/onboarding.spec.ts` e `e2e/lesson.spec.ts` (XP e conclusão) | P0 |
| 9 | **Testes unitários** lógica SRS/XP/streak/gamificação | 🟨 parcial: SM-2, nível, streak e liga | P1 |
| 9 | **Migração copy landing → i18n** (pt-BR/en-US) | ✅ landing, mockups e `/privacy` nos dicionários (`landing.*`), visual inalterado | P1 |
| 10 | **Conteúdo expandido** | ✅ entregue | P1 |
| 10 | Mais idiomas/níveis no seed | ✅ 7 idiomas no seed (ES, EN, FR, JA, ZH, IT e PT até B2); C1-C2 vem do programa gerado pelo LLM | P1 |
| 10 | Decks próprios do usuário (CRUD) | ✅ criar/renomear/apagar, cartas, SRS próprio e revisão | P1 |
| 10 | Painel admin de conteúdo (owner) | ✅ resumo por idioma e reaplicação do seed em `/sua-trilha` | P1 |
| 10 | Importação de decks (CSV/JSON/Anki) | ✅ CSV, JSON e `.apkg` (SQLite legado); `.apkg` comprimido com zstd pede exportação legacy | P2 |
| 11 | **Qdrant** (integração completa) | ✅ worker, grounding, busca híbrida e reindex blue/green | P1 |
| 12 | **TTS/STT dedicado** (Azure/Speechace) | ✅ Azure Speech em TTS e STT (o front envia WAV 16 kHz) | P2 |
| 12 | Pronúncia avançada (sílaba/fonema, IPA) | ✅ score por palavra, sílabas e IPA (espeak-ng) | P2 |
| 12 | Push-to-talk vs full-duplex | ✅ toque-para-falar + mãos livres (VAD); entrevistas em modo contínuo (full-duplex) com barge-in | P2 |
| 12 | Feedback de fala dentro da conversa | ✅ feedback falado (TTS) na prática de fala | P2 |
| 13 | **Cenários/Roleplay** | ✅ 4 cenários (A1–B2), persona no servidor e grounding | P1 |
| 13 | Nivelamento (placement test) | ✅ quiz por nível com nível gravado no perfil | P1 |
| 13 | Caderno de erros/vocabulário | ✅ abre no erro, resolve no acerto e tem lista/histórico | P1 |
| 13 | Progresso detalhado (precisão/tempo por habilidade) | ✅ página `/progresso` com acerto e tempo médio | P1 |
| 14 | **Notificações push** (lembrete de prática) | ✅ Web Push com service worker: lembrete diário no horário local mesmo com o app fechado | P2 |
| 14 | Compartilhar conquistas | ✅ Web Share/copiar link nos selos conquistados | P2 |
| 14 | Ligas com temporadas/recompensas | ✅ temporadas de 4 semanas, XP de pódio, promoção/queda e histórico | P2 |
| 15 | **Certificados** | ✅ emissão por nível concluído, página imprimível e verificação pública | P2 |
| 15 | Múltiplos idiomas simultâneos | ✅ troca do idioma ativo no menu da conta (programas por idioma já existentes) | P2 |

> **Legenda**: ⬜ TODO = não iniciado | 🟡 WIP = em progresso | ✅ DONE = concluído

---

## Segurança e privacidade
