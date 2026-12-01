"""Onboarding v3, importação de currículo e programas em background."""

from __future__ import annotations

import uuid
from typing import Any

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.generation.curriculum import validate_public_url
from app.models import CurriculumDocument, GenerationJob, LearningProgram, User

from .helpers import login, make_user

LONG_TEXT = """\
Unidade 1: Saudações e apresentações
Bom dia, boa tarde e boa noite. Meu nome é Ana e eu sou do Brasil.
Perguntas: Qual é o seu nome? De onde você é? Muito prazer em conhecer você.

Unidade 2: Números e idade
Os números de zero a mil. Quantos anos você tem? Eu tenho vinte e cinco anos.
O telefone da escola é vinte e três, quarenta e cinco, sessenta e sete.

Unidade 3: Família e casa
Minha família mora em uma casa pequena. Meu pai, minha mãe e meu irmão.
Na sala há uma mesa, quatro cadeiras e uma televisão.

Unidade 4: Rotina e horários
Eu acordo às sete horas e tomo café. Depois vou ao trabalho de ônibus.
À noite eu estudo espanhol por trinta minutos todos os dias.

Unidade 5: Compras e viagem
Quanto custa esta camisa? Eu quero comprar uma passagem para Madri.
Onde fica a estação de trem? Fica perto do centro da cidade.
"""


def onboarding_v3(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "ui_language": "pt-BR",
        "study_languages": ["es-ES"],
        "level": "B1",
        "program_mode": "standard",
        "daily_goal_minutes": 20,
    }
    payload.update(overrides)
    return payload


async def test_onboarding_v3_cria_programa_e_job(
    client: AsyncClient, session: AsyncSession
) -> None:
    await make_user(session, "v3@example.com")
    await login(client, "v3@example.com")

    response = await client.post("/me/onboarding", json=onboarding_v3())
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["level"] == "B1"
    assert data["level_band"] == "B1_B2"
    assert data["program_source"] == "topics"
    assert data["program_ids"] and data["active_program_id"] == data["program_ids"][0]

    user = await session.scalar(select(User).where(User.email == "v3@example.com"))
    assert user is not None and user.level == "B1"

    program = await session.scalar(
        select(LearningProgram).where(
            LearningProgram.id == uuid.UUID(data["active_program_id"])
        )
    )
    assert program is not None
    assert program.mode == "standard"
    assert program.total_units == 5
    assert program.total_lessons == 20
    assert program.total_exercises == 240

    job = await session.scalar(select(GenerationJob).where(GenerationJob.program_id == program.id))
    assert job is not None and job.status == "queued"

    listing = await client.get("/me/programs")
    assert listing.status_code == 200
    items = listing.json()
    assert len(items) == 1
    assert items[0]["percent"] == 0
    assert items[0]["job"]["status"] == "queued"


async def test_onboarding_v3_um_programa_por_idioma(
    client: AsyncClient, session: AsyncSession
) -> None:
    await make_user(session, "multi@example.com")
    await login(client, "multi@example.com")

    response = await client.post(
        "/me/onboarding",
        json=onboarding_v3(study_languages=["es-ES", "fr-FR"], level="ZERO"),
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert len(data["program_ids"]) == 2

    programs = list(
        await session.scalars(
            select(LearningProgram)
            .where(LearningProgram.user_id == uuid.UUID(data["id"]))
            .order_by(LearningProgram.created_at)
        )
    )
    assert {program.target_language for program in programs} == {"es-ES", "fr-FR"}
    assert sum(1 for program in programs if program.is_active) == 2


async def test_onboarding_v3_rejeita_nivel_invalido(
    client: AsyncClient, session: AsyncSession
) -> None:
    await make_user(session, "invalido@example.com")
    await login(client, "invalido@example.com")

    response = await client.post("/me/onboarding", json=onboarding_v3(level="A1_A2"))
    assert response.status_code == 422

    response = await client.post("/me/onboarding", json=onboarding_v3(level=None))
    assert response.status_code == 422


async def test_importar_texto_gera_outline_de_reserva(
    client: AsyncClient, session: AsyncSession
) -> None:
    await make_user(session, "curriculo@example.com")
    await login(client, "curriculo@example.com")

    response = await client.post(
        "/me/curriculum/text",
        json={"text": LONG_TEXT, "target_language": "es-ES", "level": "A2"},
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["source_type"] == "text"
    assert data["outline_source"] == "heuristic"
    assert len(data["outline"]["units"]) == 5
    assert data["extracted_chars"] >= len(LONG_TEXT.strip())

    document_id = data["document_id"]
    detail = await client.get(f"/me/curriculum/{document_id}")
    assert detail.status_code == 200
    assert detail.json()["outline"]["title"] == data["outline"]["title"]

    edited = data["outline"]
    edited["title"] = "Meu currículo editado"
    patched = await client.patch(f"/me/curriculum/{document_id}", json={"outline": edited})
    assert patched.status_code == 200, patched.text
    assert patched.json()["outline"]["title"] == "Meu currículo editado"

    listing = await client.get("/me/curriculum")
    assert listing.status_code == 200
    assert listing.json()[0]["document_id"] == document_id


async def test_onboarding_com_curriculo_cria_programa_curriculum(
    client: AsyncClient, session: AsyncSession
) -> None:
    await make_user(session, "programa@example.com")
    await login(client, "programa@example.com")

    imported = await client.post(
        "/me/curriculum/text",
        json={"text": LONG_TEXT, "target_language": "es-ES", "level": "A2"},
    )
    assert imported.status_code == 200, imported.text
    document_id = imported.json()["document_id"]

    response = await client.post(
        "/me/onboarding",
        json=onboarding_v3(
            level="A2",
            program_mode="curriculum",
            curriculum_document_id=document_id,
        ),
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["program_source"] == "curriculum"
    assert data["program_topics"]
    assert data["settings"]["program_mode"] == "curriculum"

    program = await session.scalar(
        select(LearningProgram).where(
            LearningProgram.id == uuid.UUID(data["active_program_id"])
        )
    )
    assert program is not None
    assert program.mode == "curriculum"
    assert program.curriculum_document_id is not None
    assert program.total_lessons == 20
    assert program.total_exercises == 240


async def test_curriculo_de_outro_usuario_nao_vaza(
    client: AsyncClient, session: AsyncSession
) -> None:
    aluno = await make_user(session, "dono@example.com")
    await make_user(session, "intruso@example.com")
    document = CurriculumDocument(
        user_id=aluno.id,
        source_type="text",
        content_hash="a" * 64,
        extracted_text=LONG_TEXT,
        outline={
            "title": "Material do dono",
            "summary": "",
            "themes": [],
            "units": [],
            "warnings": [],
        },
    )
    session.add(document)
    await session.commit()

    await login(client, "intruso@example.com")
    assert (await client.get(f"/me/curriculum/{document.id}")).status_code == 404
    response = await client.post(
        "/me/onboarding",
        json=onboarding_v3(
            program_mode="curriculum",
            curriculum_document_id=str(document.id),
        ),
    )
    assert response.status_code == 404


async def test_upload_txt_e_urls_bloqueadas(
    client: AsyncClient, session: AsyncSession
) -> None:
    await make_user(session, "arquivo@example.com")
    await login(client, "arquivo@example.com")

    upload = await client.post(
        "/me/curriculum/file",
        files={"file": ("plano.md", LONG_TEXT.encode("utf-8"), "text/markdown")},
        data={"target_language": "es-ES", "level": "A1"},
    )
    assert upload.status_code == 200, upload.text
    assert upload.json()["source_type"] == "file"
    assert upload.json()["filename"] == "plano.md"

    for url in (
        "http://127.0.0.1/curriculo",
        "http://localhost:8000/",
        "http://169.254.169.254/latest/meta-data/",
        "file:///etc/passwd",
    ):
        response = await client.post(
            "/me/curriculum/url",
            json={"url": url, "target_language": "es-ES", "level": "A1"},
        )
        assert response.status_code == 422, url

    with __import__("pytest").raises(ValueError):
        validate_public_url("http://10.0.0.1/plano")


async def test_retry_e_cancel_programa(
    client: AsyncClient, session: AsyncSession
) -> None:
    await make_user(session, "job@example.com")
    await login(client, "job@example.com")
    data = (await client.post("/me/onboarding", json=onboarding_v3())).json()
    program_id = data["active_program_id"]

    retry = await client.post(f"/me/programs/{program_id}/retry")
    assert retry.status_code == 200, retry.text
    assert retry.json()["job"]["status"] == "queued"
    assert retry.json()["job"]["attempts"] == 1

    cancel = await client.post(f"/me/programs/{program_id}/cancel")
    assert cancel.status_code == 200, cancel.text
    assert cancel.json()["status"] == "cancelled"
    assert cancel.json()["is_active"] is False


async def test_export_e_exclusao_incluem_programas(
    client: AsyncClient, session: AsyncSession
) -> None:
    await make_user(session, "export@example.com", role="owner")
    await login(client, "export@example.com")
    data = (await client.post("/me/onboarding", json=onboarding_v3())).json()

    exported = await client.get("/me/export")
    assert exported.status_code == 200
    body = exported.json()
    assert body["profile"]["level"] == "B1"
    assert body["programs"][0]["id"] == data["active_program_id"]

    deleted = await client.request(
        "DELETE", "/me", json={"password": "senha-forte-de-teste"}
    )
    assert deleted.status_code == 204
    remaining = await session.scalar(
        select(LearningProgram).where(LearningProgram.user_id == uuid.UUID(data["id"]))
    )
    assert remaining is None
