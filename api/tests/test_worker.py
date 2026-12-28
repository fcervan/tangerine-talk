"""Worker de geração: fila, plano, lições, persistência e isolamento."""

from __future__ import annotations

import json
import uuid
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.generation.worker import claim_job, execute_job
from app.models import Exercise, GenerationJob, Item, LearningProgram, Lesson, Unit
from app.providers.client import ChatResult

from .helpers import login, make_user

LONG_TEXT = """\
Unidade 1: Saudações e apresentações
Bom dia, boa tarde e boa noite. Meu nome é Ana e eu sou do Brasil.
Perguntas: Qual é o seu nome? De onde você é? Muito prazer em conhecer você.

Unidade 2: Números e idade
Os números de zero a mil. Quantos anos você tem? Eu tenho vinte e cinco anos.

Unidade 3: Família e casa
Minha família mora em uma casa pequena. Meu pai, minha mãe e meu irmão.

Unidade 4: Rotina e horários
Eu acordo às sete horas e tomo café. Depois vou ao trabalho de ônibus.

Unidade 5: Compras e viagem
Quanto custa esta camisa? Onde fica a estação de trem? Fica perto do centro.
"""

ONBOARDING = {
    "ui_language": "pt-BR",
    "study_languages": ["es-ES"],
    "level": "A1",
    "program_mode": "standard",
    "daily_goal_minutes": 15,
}


def ok(content: str) -> ChatResult:
    return ChatResult(True, "ok", content, "fake", "fake-model", 1, "")


def fail(message: str = "Nenhum provedor configurado para esta tarefa.") -> ChatResult:
    return ChatResult(False, "provider_error", "", None, None, None, message)


_LESSON_CALLS = {"n": 0}


def lesson_json(source_ref: str | None = None) -> str:
    """Lição válida para o blueprint A1: 3+3+3+3 exercícios.

    Cada resposta recebe um sufixo único (chamada + índice + habilidade) para
    não colidir com o limite de repetição entre lições do validador.
    """

    _LESSON_CALLS["n"] += 1
    suffix = f" {_LESSON_CALLS['n']}"
    ref = {"source_ref": source_ref} if source_ref else {}
    exercises: list[dict[str, Any]] = []

    def answer(base: str, index: int, skill: str) -> str:
        return f"{base}{suffix}-{index}-{skill}"

    for index in range(3):
        spoken = answer("Buenos días", index, "speaking")
        exercises.append(
            {
                "skill": "speaking",
                "type": "read_aloud",
                "prompt": f"Leia em voz alta a frase {index + 1}.",
                "answer": spoken,
                "payload": {"expected": spoken, "min_score": 60},
                "audio_text": spoken,
                "explanation": "Cumprimento usado pela manhã.",
                **ref,
            }
        )
    for index in range(3):
        heard = answer("Gracias", index, "listening")
        exercises.append(
            {
                "skill": "listening",
                "type": "listen_choose",
                "prompt": f"O que você ouviu? ({index + 1})",
                "answer": heard,
                "options": [heard, "Adiós", "Por favor"],
                "audio_text": heard,
                **ref,
            }
        )
    for index in range(3):
        written = answer("Hola", index, "writing")
        exercises.append(
            {
                "skill": "writing",
                "type": "fill_blank",
                "prompt": f"Complete a saudação {index + 1}.",
                "answer": written,
                **ref,
            }
        )
    for index in range(3):
        chosen = answer("Hola", index, "testing")
        exercises.append(
            {
                "skill": "testing",
                "type": "multiple_choice",
                "prompt": f"Escolha a tradução correta {index + 1}.",
                "answer": chosen,
                "options": [chosen, "Adiós", "Gracias"],
                **ref,
            }
        )

    payload = {
        "lesson": {
            "slug": "ignorado-o-plano-manda",
            "title": "Lição gerada",
            "objective": "Cumprimentar e se apresentar.",
            "items": [
                {
                    "front_text": answer("Buenos días", 0, "speaking"),
                    "gloss": "Bom dia",
                    "example": "Buenos días, Ana.",
                    **ref,
                }
            ],
            "exercises": exercises,
        }
    }
    return json.dumps(payload, ensure_ascii=False)


async def fake_chat(
    session: AsyncSession,
    user_id: uuid.UUID,
    task: str,
    messages: list[dict[str, str]],
    **_: Any,
) -> tuple[ChatResult, list[str]]:
    del session, user_id, task, messages
    return ok(lesson_json()), ["fake"]


async def fake_chat_curriculum(
    session: AsyncSession,
    user_id: uuid.UUID,
    task: str,
    messages: list[dict[str, str]],
    **_: Any,
) -> tuple[ChatResult, list[str]]:
    del session, user_id, task, messages
    return ok(lesson_json("Unidade 1: Saudações e apresentações")), ["fake"]


async def fake_chat_down(
    session: AsyncSession,
    user_id: uuid.UUID,
    task: str,
    messages: list[dict[str, str]],
    **_: Any,
) -> tuple[ChatResult, list[str]]:
    del session, user_id, task, messages
    return fail(), []


async def onboard(
    client: AsyncClient, session: AsyncSession, **overrides: Any
) -> LearningProgram:
    """Onboarding do usuário já autenticado; devolve o programa ativo."""

    response = await client.post("/me/onboarding", json={**ONBOARDING, **overrides})
    assert response.status_code == 200, response.text
    program_id = uuid.UUID(response.json()["active_program_id"])
    program = await session.get(LearningProgram, program_id)
    assert program is not None
    return program


async def start_program(
    client: AsyncClient, session: AsyncSession, email: str, **overrides: Any
) -> LearningProgram:
    await make_user(session, email)
    await login(client, email)
    return await onboard(client, session, **overrides)


async def run_program(
    session: AsyncSession, program: LearningProgram, chat=fake_chat
) -> str:
    job = await session.scalar(
        select(GenerationJob).where(GenerationJob.program_id == program.id)
    )
    assert job is not None
    claimed = await claim_job(session)
    assert claimed is not None and claimed.id == job.id
    return await execute_job(session, job.id, chat=chat)


async def test_worker_repete_timeout_e_conclui(
    client: AsyncClient, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Timeout é transitório: o worker repete e o programa fica pronto."""
    monkeypatch.setattr(settings, "generation_request_retries", 3)
    monkeypatch.setattr(settings, "generation_retry_base_seconds", 0.01)
    calls: dict[str, Any] = {"n": 0, "timeout": None}

    async def flaky(
        session: AsyncSession,
        user_id: uuid.UUID,
        task: str,
        messages: list[dict[str, str]],
        **kwargs: Any,
    ) -> tuple[ChatResult, list[str]]:
        del session, user_id, task, messages
        calls["n"] += 1
        calls["timeout"] = kwargs.get("timeout")
        if calls["n"] == 1:
            return (
                ChatResult(
                    False,
                    "network",
                    "",
                    "groq",
                    "openai/gpt-oss-120b",
                    None,
                    "Tempo limite (8s) ao contatar o provedor.",
                ),
                ["groq"],
            )
        return ok(lesson_json()), ["groq"]

    program = await start_program(client, session, "retry@example.com")
    status = await run_program(session, program, chat=flaky)

    assert status == "ready"
    # 1 timeout + 20 lições.
    assert calls["n"] == 21
    # A geração usa o timeout próprio, não o do teste de conexão.
    assert calls["timeout"] == settings.generation_timeout_seconds


async def test_worker_repete_cota_esgotada(
    client: AsyncClient, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """429 (cota por minuto) espera e tenta de novo."""
    monkeypatch.setattr(settings, "generation_request_retries", 2)
    monkeypatch.setattr(settings, "generation_retry_base_seconds", 0.01)
    calls: dict[str, int] = {"n": 0}

    async def quota(
        session: AsyncSession,
        user_id: uuid.UUID,
        task: str,
        messages: list[dict[str, str]],
        **_: Any,
    ) -> tuple[ChatResult, list[str]]:
        del session, user_id, task, messages
        calls["n"] += 1
        if calls["n"] == 1:
            return (
                ChatResult(
                    False,
                    "quota",
                    "",
                    "groq",
                    "openai/gpt-oss-120b",
                    None,
                    "Cota ou limite de requisições esgotado.",
                    0.0,
                    429,
                ),
                ["groq"],
            )
        return ok(lesson_json()), ["groq"]

    program = await start_program(client, session, "quota@example.com")
    status = await run_program(session, program, chat=quota)

    assert status == "ready"
    assert calls["n"] == 21


async def test_worker_para_com_chave_invalida(
    client: AsyncClient, session: AsyncSession
) -> None:
    """Chave recusada não é transitória: o job falha sem insistir 20 vezes."""
    calls: dict[str, int] = {"n": 0}

    async def invalid(
        session: AsyncSession,
        user_id: uuid.UUID,
        task: str,
        messages: list[dict[str, str]],
        **_: Any,
    ) -> tuple[ChatResult, list[str]]:
        del session, user_id, task, messages
        calls["n"] += 1
        return (
            ChatResult(
                False,
                "invalid_key",
                "",
                "groq",
                "openai/gpt-oss-120b",
                None,
                "Chave recusada pelo provedor.",
            ),
            ["groq"],
        )

    program = await start_program(client, session, "chave@example.com")
    status = await run_program(session, program, chat=invalid)

    assert status == "failed"
    assert calls["n"] <= settings.generation_max_consecutive_failures
    await session.refresh(program)
    assert program.status == "failed"
    assert program.error and "chave" in program.error.lower()


async def test_worker_termina_parcial_quando_uma_licao_falha(
    client: AsyncClient, session: AsyncSession
) -> None:
    """Uma lição problemática não derruba as outras 19."""
    from app.generation.blueprints import get_blueprint

    target_title = get_blueprint("A1").units[1].lessons[0].title
    invalid_lesson = json.dumps(
        {
            "lesson": {
                "slug": "quebrada",
                "title": "Quebrada",
                "objective": "x",
                "items": [],
                "exercises": [],
            }
        }
    )

    async def one_bad(
        session: AsyncSession,
        user_id: uuid.UUID,
        task: str,
        messages: list[dict[str, str]],
        **_: Any,
    ) -> tuple[ChatResult, list[str]]:
        del session, user_id, task
        prompt = " ".join(message["content"] for message in messages)
        if target_title in prompt:
            return ok(invalid_lesson), ["fake"]
        return ok(lesson_json()), ["fake"]

    program = await start_program(client, session, "parcial@example.com")
    status = await run_program(session, program, chat=one_bad)

    assert status == "partial"
    await session.refresh(program)
    assert program.status == "partial"
    assert program.generated_lessons == 19
    assert program.error and target_title in program.error

    job = await session.scalar(
        select(GenerationJob).where(GenerationJob.program_id == program.id)
    )
    assert job is not None
    assert job.status == "partial"
    assert job.error
    assert job.finished_at is not None

    # O retry (botão "Tentar de novo") gera só a lição que faltou.
    job.status = "queued"
    job.stage = "queued"
    program.status = "queued"
    await session.commit()
    await run_program(session, program, chat=fake_chat)
    await session.refresh(program)
    assert program.generated_lessons == 20
    assert program.status == "ready"


async def test_worker_gera_programa_completo(
    client: AsyncClient, session: AsyncSession
) -> None:
    program = await start_program(client, session, "worker@example.com")

    status = await run_program(session, program)
    assert status == "ready"

    await session.refresh(program)
    assert program.status == "ready"
    assert program.generated_units == 5
    assert program.generated_lessons == 20
    assert program.generated_exercises == 240
    assert program.finished_at is not None

    units = list(
        await session.scalars(select(Unit).where(Unit.program_id == program.id))
    )
    assert len(units) == 5
    assert all(unit.owner_user_id == program.user_id for unit in units)
    assert all(unit.scope == f"program:{program.id.hex}" for unit in units)
    assert units[1].prerequisite_id == units[0].id

    lessons = list(
        await session.scalars(
            select(Lesson).where(Lesson.unit_id.in_([unit.id for unit in units]))
        )
    )
    assert len(lessons) == 20
    assert all(lesson.source_ref is None for lesson in lessons)

    exercises = list(
        await session.scalars(
            select(Exercise).where(Exercise.lesson_id.in_([lesson.id for lesson in lessons]))
        )
    )
    assert len(exercises) == 240
    assert all(exercise.validated_at is not None for exercise in exercises)
    skills = {exercise.skill for exercise in exercises}
    assert skills == {"speaking", "listening", "writing", "testing"}

    items = list(
        await session.scalars(
            select(Item).where(Item.lesson_id.in_([lesson.id for lesson in lessons]))
        )
    )
    assert len(items) == 20

    job = await session.scalar(
        select(GenerationJob).where(GenerationJob.program_id == program.id)
    )
    assert job is not None
    assert job.status == "ready"
    assert job.done_lessons == 20
    assert job.done_exercises == 240
    # O painel mostra quem realmente respondeu (o fake do teste).
    assert job.last_provider == "fake"
    assert job.last_model == "fake-model"


async def test_conteudo_gerado_aparece_na_trilha(
    client: AsyncClient, session: AsyncSession
) -> None:
    program = await start_program(client, session, "trilha@example.com")
    await run_program(session, program)

    response = await client.get("/curriculum?target_language=es-ES")
    assert response.status_code == 200, response.text
    own_units = list(
        await session.scalars(select(Unit).where(Unit.program_id == program.id))
    )
    own_ids = {str(unit.id) for unit in own_units}
    generated = [unit for unit in response.json()["units"] if unit["id"] in own_ids]
    assert len(generated) == 5
    assert all(unit["lessons"] for unit in generated)

    lesson_id = generated[0]["lessons"][0]["id"]
    detail = await client.get(f"/curriculum/lessons/{lesson_id}")
    assert detail.status_code == 200, detail.text
    body = detail.json()
    assert body["exercises"][0]["skill"] is not None
    assert body["exercises"][0]["payload"] is not None


async def test_isolamento_entre_usuarios_na_trilha(
    client: AsyncClient, session: AsyncSession
) -> None:
    program = await start_program(client, session, "dono-trilha@example.com")
    await run_program(session, program)
    own_units = list(
        await session.scalars(select(Unit).where(Unit.program_id == program.id))
    )

    await make_user(session, "outro-trilha@example.com")
    await login(client, "outro-trilha@example.com")
    response = await client.get("/curriculum?target_language=es-ES")
    assert response.status_code == 200
    visible = {unit["id"] for unit in response.json()["units"]}
    assert not visible & {str(unit.id) for unit in own_units}

    detail = await client.get(f"/curriculum/units/{own_units[0].id}")
    assert detail.status_code == 404
    lesson = await session.scalar(
        select(Lesson).where(Lesson.unit_id == own_units[0].id)
    )
    assert lesson is not None
    assert (await client.get(f"/curriculum/lessons/{lesson.id}")).status_code == 404


async def test_worker_modo_curriculo_cita_origem(
    client: AsyncClient, session: AsyncSession
) -> None:
    await make_user(session, "curriculo-worker@example.com")
    await login(client, "curriculo-worker@example.com")
    imported = await client.post(
        "/me/curriculum/text",
        json={"text": LONG_TEXT, "target_language": "es-ES", "level": "A1"},
    )
    assert imported.status_code == 200, imported.text
    document_id = imported.json()["document_id"]

    program = await onboard(
        client,
        session,
        program_mode="curriculum",
        curriculum_document_id=document_id,
    )
    status = await run_program(session, program, chat=fake_chat_curriculum)
    assert status == "ready"

    units = list(
        await session.scalars(select(Unit).where(Unit.program_id == program.id))
    )
    assert len(units) == 5
    assert all(unit.source_ref for unit in units)
    assert units[0].title.startswith("Unidade 1") or units[0].source_ref.startswith(
        "Unidade 1"
    )

    lessons = list(
        await session.scalars(
            select(Lesson).where(Lesson.unit_id.in_([unit.id for unit in units]))
        )
    )
    exercises = list(
        await session.scalars(
            select(Exercise).where(Exercise.lesson_id.in_([lesson.id for lesson in lessons]))
        )
    )
    assert len(exercises) == 240
    assert all(exercise.source_ref for exercise in exercises)
    assert all(lesson.source_ref for lesson in lessons)


async def test_worker_falha_sem_provedor(
    client: AsyncClient, session: AsyncSession
) -> None:
    program = await start_program(client, session, "sem-provedor@example.com")
    status = await run_program(session, program, chat=fake_chat_down)
    assert status == "failed"

    await session.refresh(program)
    assert program.status == "failed"
    assert program.error and "provedor" in program.error.lower()

    job = await session.scalar(
        select(GenerationJob).where(GenerationJob.program_id == program.id)
    )
    assert job is not None
    assert job.status == "failed"
    assert job.error


async def test_worker_retoma_sem_duplicar(
    client: AsyncClient, session: AsyncSession
) -> None:
    program = await start_program(client, session, "retoma@example.com")
    assert await run_program(session, program) == "ready"

    # Simula um reinício: o job volta para a fila e o worker roda de novo.
    job = await session.scalar(
        select(GenerationJob).where(GenerationJob.program_id == program.id)
    )
    assert job is not None
    job.status = "queued"
    job.stage = "queued"
    program.status = "queued"
    await session.commit()

    claimed = await claim_job(session)
    assert claimed is not None
    assert await execute_job(session, job.id, chat=fake_chat) == "ready"

    lessons = await session.scalar(
        select(func.count())
        .select_from(Lesson)
        .join(Unit, Lesson.unit_id == Unit.id)
        .where(Unit.program_id == program.id)
    )
    exercises = await session.scalar(
        select(func.count())
        .select_from(Exercise)
        .join(Lesson, Exercise.lesson_id == Lesson.id)
        .join(Unit, Lesson.unit_id == Unit.id)
        .where(Unit.program_id == program.id)
    )
    assert lessons == 20
    assert exercises == 240


def test_parse_lesson_aceita_json_com_cerca() -> None:
    from app.generation.worker import parse_lesson

    raw = "```json\n" + lesson_json() + "\n```"
    draft = parse_lesson(raw)
    assert len(draft.exercises) == 12
