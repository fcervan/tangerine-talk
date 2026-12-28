"""Entrevistas guiadas: roteiro, progressão, relatório, XP e CV profissional."""

from __future__ import annotations

import base64

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.content.seed import seed_content
from app.gamification import service as gamification
from app.interviews import service as interview_service
from app.models import Exercise, Item, Lesson, Unit, User, UserExerciseAttempt, UserLessonProgress

from .helpers import PASSWORD, login, make_user

FAKE_AUDIO = {
    "audio_base64": base64.b64encode(b"fake-mp3").decode("ascii"),
    "content_type": "audio/mpeg",
    "provider": "kokoro",
    "model": "kokoro-v1",
}


@pytest.fixture(autouse=True)
def fake_tts(monkeypatch: pytest.MonkeyPatch) -> None:
    async def _fake_synthesize(
        session: AsyncSession, user: User, text: str, language: str
    ) -> dict[str, object]:
        return dict(FAKE_AUDIO)

    monkeypatch.setattr(interview_service, "synthesize_line", _fake_synthesize)


async def prepared_user(
    session: AsyncSession, email: str = "aluno@example.com", target: str = "es"
) -> User:
    user = await make_user(session, email)
    user.ui_language = "pt-BR"
    user.target_language = target
    user.study_languages = [target]
    user.onboarding_completed = True
    await session.commit()
    return user


async def mark_lesson_done(session: AsyncSession, user: User, target: str = "es") -> Lesson:
    lesson = await session.scalar(
        select(Lesson)
        .join(Unit, Unit.id == Lesson.unit_id)
        .where(Unit.target_language == target)
        .order_by(Lesson.order_index)
        .limit(1)
    )
    assert lesson is not None
    session.add(UserLessonProgress(user_id=user.id, lesson_id=lesson.id, score=100))
    await session.commit()
    return lesson


async def mark_items_learned(
    session: AsyncSession, user: User, target: str = "es", count: int = 15
) -> None:
    rows = await session.execute(
        select(Exercise.id, Exercise.lesson_id)
        .join(Lesson, Lesson.id == Exercise.lesson_id)
        .join(Unit, Unit.id == Lesson.unit_id)
        .where(Unit.target_language == target, Exercise.item_id.is_not(None))
        .limit(count)
    )
    exercises = rows.all()
    assert len(exercises) >= count
    for exercise_id, lesson_id in exercises:
        session.add(
            UserExerciseAttempt(
                user_id=user.id,
                lesson_id=lesson_id,
                exercise_id=exercise_id,
                is_correct=True,
                score=100,
            )
        )
    await session.commit()


async def test_meta_mostra_estagios_e_vocabulario_aprendido(
    client: AsyncClient, session: AsyncSession
) -> None:
    await seed_content(session, target_language="es")
    user = await prepared_user(session)
    await mark_items_learned(session, user, count=15)
    await mark_lesson_done(session, user)
    await login(client, "aluno@example.com")

    response = await client.get("/interviews/meta")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["target_language"] == "es"
    assert body["learned_items"] >= 5
    assert body["xp_reward"] == interview_service.XP_PER_INTERVIEW
    stages = {stage["stage"]: stage for stage in body["stages"]}
    assert stages[0]["unlocked"] is True
    assert stages[1]["unlocked"] is True
    assert body["next_stage_hint"] is None


async def test_entrevista_guiada_completa_paga_xp_e_gera_relatorio(
    client: AsyncClient, session: AsyncSession
) -> None:
    await seed_content(session, target_language="es")
    await prepared_user(session)
    await login(client, "aluno@example.com")

    meta = (await client.get("/interviews/meta")).json()
    assert meta["stages"][1]["unlocked"] is False

    started = await client.post("/interviews", json={"stage": 0})
    assert started.status_code == 201, started.text
    body = started.json()
    interview_id = body["session"]["id"]
    assert body["reply"]["text"] == "¡Buenos días! Bienvenido."
    assert body["reply"]["translation"] == "Bom dia! Seja bem-vindo."
    assert body["tts_ok"] is True
    assert body["audio"]["audio_base64"]
    assert [turn["role"] for turn in body["session"]["turns"]] == ["interviewer"]

    answers = [
        ("hola", "ask", "¿Cómo estás?"),
        ("Estoy bien, gracias.", "ask", "¿Cómo te llamas?"),
        ("Me llamo Ana.", "ask", "¡Gracias! ¡Adiós, hasta pronto!"),
        ("adiós, hasta luego", "end", "¡Fue un placer hablar contigo!"),
    ]
    last = None
    for text, expected_action, expected_reply in answers:
        response = await client.post(
            f"/interviews/{interview_id}/turn",
            json={"text": text, "duration_ms": 3000},
        )
        assert response.status_code == 200, response.text
        last = response.json()
        assert last["action"] == expected_action, (text, last)
        assert last["reply"]["text"] == expected_reply
        assert last["matched"] is True

    assert last is not None
    session_out = last["session"]
    assert session_out["status"] == "completed"
    assert session_out["score"] is not None and session_out["score"] >= 60
    assert session_out["xp_awarded"] == interview_service.XP_PER_INTERVIEW
    dimensions = {d["key"]: d for d in session_out["report"]["dimensions"]}
    assert dimensions["participation"]["score"] == 30
    assert dimensions["comprehension"]["score"] == 40
    assert len(session_out["report"]["phrases"]) == 5

    owner = await _user(session)
    gam = await gamification.get_or_create_gamification(session, owner.id)
    assert gam.xp >= interview_service.XP_PER_INTERVIEW
    assert gam.total_conversations == 1

    # Turno depois de encerrada é recusado.
    closed = await client.post(f"/interviews/{interview_id}/turn", json={"text": "hola"})
    assert closed.status_code == 409

    history = (await client.get("/interviews")).json()
    assert len(history) == 1
    assert history[0]["status"] == "completed"

    detail = await client.get(f"/interviews/{interview_id}")
    assert detail.status_code == 200
    assert len(detail.json()["turns"]) == 9


async def _user(session: AsyncSession) -> User:
    user = await session.scalar(select(User).where(User.email == "aluno@example.com"))
    assert user is not None
    return user


async def test_resposta_errada_pede_para_repetir_e_depois_avanca(
    client: AsyncClient, session: AsyncSession
) -> None:
    await seed_content(session, target_language="es")
    await prepared_user(session)
    await login(client, "aluno@example.com")
    interview_id = (await client.post("/interviews", json={"stage": 0})).json()["session"]["id"]

    retry = await client.post(f"/interviews/{interview_id}/turn", json={"text": "banana"})
    assert retry.status_code == 200
    body = retry.json()
    assert body["matched"] is False
    assert body["action"] == "retry"
    assert body["reply"]["text"] == "Lo siento, ¿puedes repetir?"

    # Mesmo errando de novo, o roteiro avança (não trava o aluno).
    again = await client.post(f"/interviews/{interview_id}/turn", json={"text": "banana"})
    assert again.status_code == 200
    assert again.json()["action"] == "ask"
    assert again.json()["reply"]["text"] == "¿Cómo estás?"

    repeat = await client.post(f"/interviews/{interview_id}/repeat")
    assert repeat.status_code == 200
    assert repeat.json()["audio_base64"]


async def test_estagio_1_exige_progresso(client: AsyncClient, session: AsyncSession) -> None:
    await seed_content(session, target_language="es")
    user = await prepared_user(session)
    await login(client, "aluno@example.com")

    blocked = await client.post("/interviews", json={"stage": 1})
    assert blocked.status_code == 409

    await mark_lesson_done(session, user)
    started = await client.post("/interviews", json={"stage": 1})
    assert started.status_code == 201, started.text
    assert started.json()["reply"]["text"].startswith("¡Hola! Vamos a practicar")


async def test_encerrar_cedo_nao_paga_xp_e_isolamento_entre_usuarios(
    client: AsyncClient, session: AsyncSession
) -> None:
    await seed_content(session, target_language="es")
    await prepared_user(session)
    await login(client, "aluno@example.com")
    interview_id = (await client.post("/interviews", json={"stage": 0})).json()["session"]["id"]

    ended = await client.post(f"/interviews/{interview_id}/end")
    assert ended.status_code == 200
    body = ended.json()
    assert body["status"] == "abandoned"
    assert body["report"] is None
    assert body["xp_awarded"] == 0

    # Outro usuário não enxerga nem mexe na entrevista.
    await prepared_user(session, email="outro@example.com")
    await client.post("/auth/logout")
    await login(client, "outro@example.com")
    assert (await client.get(f"/interviews/{interview_id}")).status_code == 404
    assert (
        await client.post(f"/interviews/{interview_id}/turn", json={"text": "hola"})
    ).status_code == 404
    assert (await client.get("/interviews")).json() == []

    await client.post("/auth/logout")
    await login(client, "aluno@example.com")
    deleted = await client.delete(f"/interviews/{interview_id}")
    assert deleted.status_code == 204
    assert (await client.get(f"/interviews/{interview_id}")).status_code == 404


async def test_resume_crud_texto_upload_e_ativo_unico(
    client: AsyncClient, session: AsyncSession
) -> None:
    await prepared_user(session)
    await login(client, "aluno@example.com")

    text = (
        "Ana Souza\nAnalista de dados\n\nHabilidades\nPython, SQL, Power BI\n\n"
        "Experiência\nAnalista de dados na Acme (2021-2024)"
    )
    created = await client.post("/resumes", data={"text": text, "title": "CV principal"})
    assert created.status_code == 201, created.text
    first = created.json()
    assert first["is_active"] is True
    assert first["profile"]["headline"] == "Ana Souza"
    assert "Python" in first["profile"]["skills"]

    upload = await client.post(
        "/resumes",
        files={"file": ("cv.txt", text.encode("utf-8"), "text/plain")},
        data={"title": "CV enviado"},
    )
    assert upload.status_code == 201, upload.text
    second = upload.json()
    assert second["is_active"] is False
    assert second["source"] == "upload"
    assert second["size_bytes"] == len(text.encode("utf-8"))

    activated = await client.post(f"/resumes/{second['id']}/activate")
    assert activated.status_code == 200
    assert activated.json()["is_active"] is True

    patched = await client.patch(
        f"/resumes/{second['id']}",
        json={"title": "CV novo", "profile": {"headline": "Cientista de dados", "skills": ["SQL"]}},
    )
    assert patched.status_code == 200
    assert patched.json()["profile"]["headline"] == "Cientista de dados"
    assert patched.json()["profile"]["skills"] == ["SQL"]

    # Apagar o ativo promove o outro.
    removed = await client.delete(f"/resumes/{second['id']}")
    assert removed.status_code == 204
    listing = (await client.get("/resumes")).json()
    assert len(listing) == 1
    assert listing[0]["is_active"] is True

    too_short = await client.post("/resumes", data={"text": "curto"})
    assert too_short.status_code == 422

    await prepared_user(session, email="outro@example.com")
    await client.post("/auth/logout")
    await login(client, "outro@example.com")
    assert (await client.get("/resumes")).json() == []
    assert (await client.delete(f"/resumes/{listing[0]['id']}")).status_code == 404


async def test_export_e_exclusao_de_conta_incluem_entrevistas(
    client: AsyncClient, session: AsyncSession
) -> None:
    await seed_content(session, target_language="es")
    await prepared_user(session)
    await login(client, "aluno@example.com")
    await client.post(
        "/resumes", data={"text": "Ana Souza\nAnalista de dados\nHabilidades: Python, SQL"}
    )
    await client.post("/interviews", json={"stage": 0})

    exported = await client.get("/me/export")
    assert exported.status_code == 200
    payload = exported.json()
    assert len(payload["resumes"]) == 1
    assert len(payload["interviews"]) == 1

    deleted = await client.request("DELETE", "/me", json={"password": PASSWORD})
    assert deleted.status_code == 204
    remaining = await session.scalar(select(Item).limit(1))
    assert remaining is not None  # conteúdo oficial não é afetado


async def test_entrevista_em_outro_idioma_suportado(
    client: AsyncClient, session: AsyncSession
) -> None:
    await seed_content(session, target_language="en")
    await prepared_user(session, target="en-US")
    await login(client, "aluno@example.com")
    started = await client.post("/interviews", json={"stage": 0})
    assert started.status_code == 201, started.text
    body = started.json()
    assert body["reply"]["text"] == "Good morning! Welcome."
    assert body["reply"]["translation"] == "Bom dia! Seja bem-vindo."


async def test_repetir_entrevista_nao_paga_xp_de_novo(
    client: AsyncClient, session: AsyncSession
) -> None:
    await seed_content(session, target_language="es")
    await prepared_user(session)
    await login(client, "aluno@example.com")

    async def complete(stage: int = 0) -> dict[str, object]:
        started = (await client.post("/interviews", json={"stage": stage})).json()
        interview_id = started["session"]["id"]
        last: dict[str, object] = {}
        for text in ("hola", "Estoy bien, gracias.", "Me llamo Ana.", "adiós"):
            response = await client.post(f"/interviews/{interview_id}/turn", json={"text": text})
            assert response.status_code == 200
            last = response.json()
        return last["session"]  # type: ignore[return-value]

    first = await complete()
    assert first["xp_awarded"] == interview_service.XP_PER_INTERVIEW
    second = await complete()
    assert second["status"] == "completed"
    assert second["xp_awarded"] == 0
    assert second["report"] is not None

    owner = await _user(session)
    gam = await gamification.get_or_create_gamification(session, owner.id)
    assert gam.xp == interview_service.XP_PER_INTERVIEW


async def test_encerrar_no_meio_guarda_relatorio_sem_xp(
    client: AsyncClient, session: AsyncSession
) -> None:
    await seed_content(session, target_language="es")
    await prepared_user(session)
    await login(client, "aluno@example.com")
    interview_id = (await client.post("/interviews", json={"stage": 0})).json()["session"]["id"]

    turn = await client.post(f"/interviews/{interview_id}/turn", json={"text": "hola"})
    assert turn.status_code == 200
    ended = await client.post(f"/interviews/{interview_id}/end")
    assert ended.status_code == 200
    body = ended.json()
    assert body["status"] == "completed"
    assert body["score"] is not None
    assert body["report"] is not None
    assert body["xp_awarded"] == 0

    owner = await _user(session)
    gam = await gamification.get_or_create_gamification(session, owner.id)
    assert gam.xp == 0
