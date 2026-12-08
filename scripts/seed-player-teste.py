"""Cria um usuário de teste com uma lição que tem todos os tipos de exercício.

Serve para validar o player por habilidade (fala, escuta, escrita, testes)
sem esperar a geração por LLM.

Uso (com a API rodando em :8010):

    cd api && PYTHONPATH=. uv run python ../scripts/seed-player-teste.py

O script imprime o id da lição criada — use-o em `E2E_LESSON_ID`.
A credencial do usuário de teste é `player-teste@example.com` /
`senha-forte-de-teste` (apenas para desenvolvimento local).

Rodando dentro do container da API (`SEED_API_URL=http://localhost:8000`),
o Playwright usa este script como preparação do E2E (`e2e/global-setup.ts`).
"""

from __future__ import annotations

import asyncio
import os
import uuid

import httpx
from sqlalchemy import delete, select

from app.db import dispose_engine, get_session_factory
from app.models import Exercise, Item, Lesson, Unit, User

BASE = os.environ.get("SEED_API_URL", "http://localhost:8010")
EMAIL = "player-teste@example.com"
PASSWORD = "senha-forte-de-teste"
TARGET_LANGUAGE = "es-ES"


async def main() -> int:
    with httpx.Client(base_url=BASE, timeout=60.0) as client:
        r = client.post(
            "/auth/register-public",
            json={"name": "Player Teste", "email": EMAIL, "password": PASSWORD},
        )
        if r.status_code == 201:
            print("usuário criado")
        elif r.status_code in (400, 409):
            print("usuário já existe")
            client.post("/auth/login", json={"email": EMAIL, "password": PASSWORD})
        else:
            print(r.status_code, r.text[:200])
            return 1

    factory = get_session_factory()
    async with factory() as session:
        user = await session.scalar(select(User).where(User.email == EMAIL))
        assert user is not None
        user.target_language = TARGET_LANGUAGE
        user.onboarding_completed = True
        await session.commit()

        # Limpa a lição de teste anterior.
        old = await session.scalar(
            select(Unit).where(Unit.owner_user_id == user.id, Unit.slug == "player-teste")
        )
        if old is not None:
            await session.execute(delete(Unit).where(Unit.id == old.id))
            await session.commit()

        unit = Unit(
            target_language=TARGET_LANGUAGE,
            level="A1",
            slug="player-teste",
            title="Teste do player",
            description="Lição com todos os tipos de exercício.",
            scope=f"program:{uuid.uuid4().hex}",
            owner_user_id=user.id,
            order_index=0,
            is_published=True,
        )
        session.add(unit)
        await session.flush()

        lesson = Lesson(
            unit_id=unit.id,
            slug="player-completo",
            title="Todas as habilidades",
            order_index=0,
            xp_reward=20,
            is_published=True,
        )
        session.add(lesson)
        await session.flush()

        item = Item(
            lesson_id=lesson.id,
            kind="word",
            front_text="perro",
            example="El perro es pequeño.",
            order_index=0,
        )
        session.add(item)
        await session.flush()

        exercises = [
            Exercise(
                lesson_id=lesson.id,
                type="read_aloud",
                skill="speaking",
                prompt="Leia em voz alta: \"Me llamo Ana\".",
                answer="Me llamo Ana",
                audio_text="Me llamo Ana",
                payload={"expected": "Me llamo Ana", "min_score": 60},
                explanation="Pronuncie claramente o seu nome.",
                order_index=0,
            ),
            Exercise(
                lesson_id=lesson.id,
                type="repeat_after",
                skill="speaking",
                prompt="Repita após a gravação: \"Tengo veinticinco años\".",
                answer="Tengo veinticinco años",
                audio_text="Tengo veinticinco años",
                payload={"expected": "Tengo veinticinco años", "min_score": 60},
                order_index=1,
            ),
            Exercise(
                lesson_id=lesson.id,
                type="answer_spoken",
                skill="speaking",
                prompt="Como você se apresenta? Diga: \"Soy产阶级\".",
                answer="Soyエット",
                audio_text="Soyopa",
                payload={"expected": "Soyopa", "min_score": 60},
                order_index=2,
            ),
            Exercise(
                lesson_id=lesson.id,
                type="listen_choose",
                skill="listening",
                prompt="O que você ouviu?",
                answer="Gracias",
                options=["Gracias", "Adiós", "Por favor"],
                audio_text="Gracias",
                order_index=3,
            ),
            Exercise(
                lesson_id=lesson.id,
                type="listen_type",
                skill="listening",
                prompt="Escreva o que você ouviu.",
                answer="Buenos días",
                audio_text="Buenos días",
                payload={"answer_normalized": "buenos dias"},
                order_index=4,
            ),
            Exercise(
                lesson_id=lesson.id,
                type="dictation",
                skill="listening",
                prompt="Escreva a frase que ouviu.",
                answer="Me llamo Ana",
                audio_text="Me llamo Ana",
                payload={"answer_normalized": "me llamo ana"},
                order_index=5,
            ),
            Exercise(
                lesson_id=lesson.id,
                type="sentence_tiles",
                skill="writing",
                prompt="Monte a frase: \"Me llamo Ana\".",
                answer="Me llamo Ana",
                payload={"tiles": ["Me", "llamo", "Ana"]},
                order_index=6,
            ),
            Exercise(
                lesson_id=lesson.id,
                type="order_words",
                skill="writing",
                prompt="Coloque as palavras na ordem.",
                answer="Buenos días",
                payload={"tiles": ["Buenos", "días"]},
                order_index=7,
            ),
            Exercise(
                lesson_id=lesson.id,
                type="fill_blank",
                skill="writing",
                prompt="Complete: \"Mi nombre ___ Ana\".",
                answer="es",
                order_index=8,
            ),
            Exercise(
                lesson_id=lesson.id,
                type="translate_write",
                skill="writing",
                prompt="Traduza para espanhol: \"O cachorro é pequeno\".",
                answer="El perro es pequeño",
                order_index=9,
            ),
            Exercise(
                lesson_id=lesson.id,
                type="multiple_choice",
                skill="testing",
                prompt="Como se diz \"cachorro\" em espanhol?",
                answer="perro",
                options=["perro", "gato", "casa"],
                order_index=10,
            ),
            Exercise(
                lesson_id=lesson.id,
                type="matching",
                skill="testing",
                prompt="Ligue as traduções.",
                answer="perro=dog,gato=cat",
                payload={
                    "pairs": [
                        {"left": "perro", "right": "dog"},
                        {"left": "gato", "right": "cat"},
                        {"left": "casa", "right": "house"},
                    ]
                },
                order_index=11,
            ),
            Exercise(
                lesson_id=lesson.id,
                type="flashcard",
                skill="testing",
                prompt="Qual é a tradução de \"casa\"?",
                answer="house",
                item_id=item.id,
                order_index=12,
            ),
            Exercise(
                lesson_id=lesson.id,
                type="image_naming",
                skill="testing",
                prompt="",
                answer="manzana",
                image_static="apple.svg",
                image_prompt="A simple flat illustration of an apple",
                order_index=13,
            ),
        ]
        for exercise in exercises:
            session.add(exercise)
        await session.commit()

        print(f"unidade:     {unit.id}")
        print(f"lição:       {lesson.id}")
        print(f"exercícios:  {len(exercises)}")
        print(f"\nE2E_LESSON_ID={lesson.id} node scripts/validar-player.js")
    await dispose_engine()
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
