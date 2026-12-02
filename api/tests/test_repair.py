"""Reparo determinístico: as falhas mecânicas viram conteúdo válido."""

from __future__ import annotations

from app.generation.blueprints import get_blueprint
from app.generation.repair import repair_lesson_draft
from app.generation.schemas import ExerciseDraft, ItemDraft, LessonDraft
from app.generation.validator import validate_lesson_draft

BLUEPRINT = get_blueprint("A1")


def make_draft(exercises: list[ExerciseDraft]) -> LessonDraft:
    return LessonDraft(
        slug="a1-greetings-1",
        title="Apresentações",
        objective="Apresentar-se.",
        items=[
            ItemDraft(front_text="perro", gloss="dog"),
            ItemDraft(front_text="gato", gloss="cat"),
        ],
        exercises=exercises,
    )


def test_blocos_refeitos_a_partir_da_resposta() -> None:
    """Falha real do Groq: os blocos não formavam a resposta esperada."""
    exercise = ExerciseDraft(
        skill="writing",
        type="sentence_tiles",
        prompt="Monte a frase.",
        answer="Me llamo Carlos",
        payload={"tiles": ["Carlos", "Me", "llamo"]},
    )
    fixes = repair_lesson_draft(make_draft([exercise]))

    assert exercise.payload["tiles"] == ["Me", "llamo", "Carlos"]
    assert fixes


def test_blocos_criados_quando_faltam() -> None:
    exercise = ExerciseDraft(
        skill="writing",
        type="sentence_tiles",
        prompt="Monte a frase.",
        answer="Me llamo Ana",
    )
    repair_lesson_draft(make_draft([exercise]))

    assert exercise.payload["tiles"] == ["Me", "llamo", "Ana"]


def test_resposta_vazia_recuperada_do_esperado() -> None:
    """Falha real do Groq: `answer` vazio derrubava a lição inteira."""
    exercise = ExerciseDraft(
        skill="speaking",
        type="read_aloud",
        prompt="Leia em voz alta.",
        answer="",
        audio_text="Buenos días",
        payload={"expected": "Buenos días", "min_score": 60},
    )
    repair_lesson_draft(make_draft([exercise]))

    assert exercise.answer == "Buenos días"


def test_transcricao_normalizada_e_audio_preenchidos() -> None:
    exercise = ExerciseDraft(
        skill="listening",
        type="dictation",
        prompt="Escreva o que ouviu.",
        answer="Buenos días",
    )
    repair_lesson_draft(make_draft([exercise]))

    assert exercise.payload["answer_normalized"] == "buenos dias"
    assert exercise.audio_text == "Buenos días"


def test_alternativas_invalidas_viram_tipo_simples() -> None:
    """Alternativa curta não pode derrubar a lição: vira resposta livre."""
    multiple = ExerciseDraft(
        skill="testing",
        type="multiple_choice",
        prompt="Qual é a tradução?",
        answer="Hola",
        options=["Hola"],
    )
    listen = ExerciseDraft(
        skill="listening",
        type="listen_choose",
        prompt="O que você ouviu?",
        answer="Gracias",
        options=["Gracias"],
        audio_text="Gracias",
    )
    repair_lesson_draft(make_draft([multiple, listen]))

    assert multiple.type == "flashcard"
    assert multiple.options is None
    assert listen.type == "listen_type"
    assert listen.options is None
    assert listen.payload["answer_normalized"] == "gracias"


def test_matching_sem_pares_usa_o_vocabulario_da_licao() -> None:
    exercise = ExerciseDraft(
        skill="testing",
        type="matching",
        prompt="Ligue as Traduções.",
        answer="perro = dog",
    )
    repair_lesson_draft(make_draft([exercise]))

    pairs = exercise.payload["pairs"]
    assert len(pairs) == 2
    assert pairs[0] == {"left": "perro", "right": "dog"}


def test_matching_com_resposta_vazia_monta_a_resposta() -> None:
    """Falha real do Groq: `matching` sem `answer` reprovava a lição."""
    exercise = ExerciseDraft(
        skill="testing",
        type="matching",
        prompt="Ligue as traduções.",
        answer="",
    )
    repair_lesson_draft(make_draft([exercise]))

    assert exercise.answer
    assert "perro=dog" in exercise.answer


def test_matching_nao_usa_o_limite_de_palavras() -> None:
    """No `matching` o aluno liga pares: a chave pode ter vários pares."""
    exercise = ExerciseDraft(
        skill="testing",
        type="matching",
        prompt="Ligue as traduções.",
        answer="perro=dog, gato=cat, casa=house, livro=book",
        payload={
            "pairs": [
                {"left": "perro", "right": "dog"},
                {"left": "gato", "right": "cat"},
                {"left": "casa", "right": "house"},
                {"left": "livro", "right": "book"},
            ]
        },
    )
    draft = make_draft([exercise])
    repair_lesson_draft(draft)
    report = validate_lesson_draft(draft, BLUEPRINT, partial=True)

    assert report.approved, report.errors


def test_item_vazio_e_removido() -> None:
    draft = make_draft(
        [
            ExerciseDraft(
                skill="testing",
                type="flashcard",
                prompt="Qual é a tradução?",
                answer="perro",
            )
        ]
    )
    draft.items.append(ItemDraft(front_text="", gloss=""))
    fixes = repair_lesson_draft(draft)

    assert len(draft.items) == 2
    assert fixes


def test_licao_com_erros_mecanicos_passa_no_validador() -> None:
    """O cenário real: lição inteira com erros mecânicos vira válida."""
    exercises = [
        ExerciseDraft(
            skill="speaking",
            type="read_aloud",
            prompt=f"Fala {index}: leia.",
            answer="Buenos días",
            audio_text="Buenos días",
            payload={},
        )
        for index in range(3)
    ]
    exercises += [
        ExerciseDraft(
            skill="listening",
            type="listen_choose",
            prompt=f"Escuta {index}: o que ouviu?",
            answer="Gracias",
            options=["Gracias"],
            audio_text="Gracias",
        )
        for index in range(3)
    ]
    exercises += [
        ExerciseDraft(
            skill="writing",
            type="sentence_tiles",
            prompt=f"Escrita {index}: monte a frase.",
            answer="Me llamo Ana",
            payload={"tiles": ["Ana"]},
        )
        for index in range(3)
    ]
    exercises += [
        ExerciseDraft(
            skill="testing",
            type="matching",
            prompt=f"Teste {index}: ligue.",
            answer="perro = dog",
        )
        for index in range(3)
    ]

    draft = make_draft(exercises)
    repair_lesson_draft(draft)
    report = validate_lesson_draft(draft, BLUEPRINT)

    assert report.approved, report.errors
