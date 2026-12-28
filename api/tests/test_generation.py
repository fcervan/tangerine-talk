"""Blueprints, prompts e validador determinístico da geração."""

from __future__ import annotations

import pytest

from app.generation import (
    LessonDraft,
    LevelBlueprint,
    ProgramPlan,
    curriculum_outline_prompt,
    get_blueprint,
    lesson_generation_prompt,
    program_plan_prompt,
    script_profile,
    validate_lesson_draft,
    validate_program_plan,
    validation_prompt,
)
from app.generation.blueprints import (
    EXERCISES_PER_LESSON,
    LESSONS_PER_UNIT,
    UNITS_PER_LEVEL,
    SkillMix,
    all_blueprints,
)
from app.generation.schemas import ExerciseDraft, ItemDraft, UnitDraft
from app.generation.validator import normalize_text
from app.models.constants import EXERCISE_SKILLS, LEVELS


def make_draft(blueprint: LevelBlueprint, *, total: int | None = None) -> LessonDraft:
    """Lição válida: distribuição do blueprint e conteúdo mínimo de cada tipo."""

    counts = blueprint.skill_counts()
    exercises: list[ExerciseDraft] = []
    builders = {
        "speaking": lambda i: ExerciseDraft(
            skill="speaking",
            type="read_aloud",
            prompt=f"Fala {i}: leia em voz alta.",
            answer="Bom dia",
            audio_text="Bom dia",
            payload={"expected": "Bom dia", "min_score": 60},
        ),
        "listening": lambda i: ExerciseDraft(
            skill="listening",
            type="listen_choose",
            prompt=f"Escuta {i}: o que você ouviu?",
            answer="Bom dia",
            options=["Bom dia", "Boa noite", "Até logo"],
            audio_text="Bom dia",
        ),
        "writing": lambda i: ExerciseDraft(
            skill="writing",
            type="fill_blank",
            prompt=f"Escrita {i}: complete a frase.",
            answer="Bom dia",
        ),
        "testing": lambda i: ExerciseDraft(
            skill="testing",
            type="flashcard",
            prompt=f"Teste {i}: qual é a tradução?",
            answer="Bom dia",
        ),
    }
    for skill in EXERCISE_SKILLS:
        for index in range(counts[skill]):
            exercises.append(builders[skill](index))

    if total is not None:
        exercises = exercises[:total]

    return LessonDraft(
        slug="a1-greetings-1",
        title="Apresentações · nome e idade",
        objective="Apresentar-se.",
        items=[ItemDraft(front_text="Bom dia", gloss="Good morning")],
        exercises=exercises,
    )


def make_plan(blueprint: LevelBlueprint, *, mode: str = "standard") -> ProgramPlan:
    return ProgramPlan(
        target_language="pt-BR",
        level=blueprint.level,
        mode=mode,  # type: ignore[arg-type]
        summary="Plano de teste.",
        units=[
            UnitDraft(
                slug=unit.slug,
                title=unit.title,
                goal=unit.goal,
                source_ref="capítulo 1" if mode == "curriculum" else None,
            )
            for unit in blueprint.units
        ],
    )


def test_all_levels_have_a_complete_blueprint() -> None:
    assert {blueprint.level for blueprint in all_blueprints()} == set(LEVELS)

    for blueprint in all_blueprints():
        assert len(blueprint.units) == UNITS_PER_LEVEL
        assert blueprint.total_lessons == UNITS_PER_LEVEL * LESSONS_PER_UNIT
        assert blueprint.total_exercises == blueprint.total_lessons * EXERCISES_PER_LESSON
        assert 20 <= blueprint.total_lessons <= 24
        assert 10 <= blueprint.exercises_per_lesson <= 14
        assert 200 <= blueprint.total_exercises <= 240
        assert sum(blueprint.skill_counts().values()) == blueprint.exercises_per_lesson
        # Toda lição precisa de slug, título e objetivo.
        assert all(
            lesson.slug and lesson.title and lesson.objective for lesson in blueprint.lessons
        )


def test_zero_level_covers_alphabet_numbers_words_and_phrases() -> None:
    zero = get_blueprint("ZERO")
    topics = " ".join(
        topic for unit in zero.units for topic in unit.topics
    ).casefold()

    assert "alfabeto" in topics
    assert "unidade" in topics and "dezena" in topics
    assert "centena" in topics and "milhar" in topics
    assert "palavras" in topics
    assert "bom dia" in topics
    assert "seu nome" in topics
    assert "gramática abstrata" in zero.guidance


def test_skill_mix_always_sums_the_lesson_size() -> None:
    for total in range(10, 15):
        counts = SkillMix(speaking=2, listening=2, writing=5, testing=3).counts(total)
        assert sum(counts.values()) == total
        assert counts["writing"] >= counts["speaking"]


def test_invalid_level_and_skills() -> None:
    with pytest.raises(ValueError):
        get_blueprint("A3")
    with pytest.raises(ValueError):
        SkillMix(speaking=0, listening=0, writing=0, testing=0).counts()


def test_script_profiles() -> None:
    assert script_profile("ja-JP").needs_transliteration is True
    assert script_profile("zh-CN").needs_transliteration is True
    assert script_profile("es-ES").needs_transliteration is False
    assert script_profile("xx-XX").script == "latim"


def test_program_prompt_mentions_volume_and_curriculum() -> None:
    blueprint = get_blueprint("A2")
    standard = program_plan_prompt(
        blueprint, target_language="es-ES", ui_language="pt-BR"
    )
    assert str(blueprint.total_lessons) in standard.user
    assert "temas clássicos" in standard.user
    assert "CURRÍCULO FORNECIDO" not in standard.user

    grounded = program_plan_prompt(
        blueprint,
        target_language="es-ES",
        ui_language="pt-BR",
        curriculum_excerpt="Unidade 1: saudações.",
    )
    assert "CURRÍCULO FORNECIDO PELO USUÁRIO" in grounded.user
    assert "Unidade 1: saudações." in grounded.user


def test_lesson_prompt_has_skill_distribution_and_types() -> None:
    blueprint = get_blueprint("B1")
    lesson = blueprint.lessons[0]
    prompt = lesson_generation_prompt(
        blueprint,
        lesson,
        target_language="en-US",
        ui_language="pt-BR",
        script=script_profile("en-US"),
    )
    counts = blueprint.skill_counts()
    assert f"Fala {counts['speaking']}" in prompt.user
    assert f"Escuta {counts['listening']}" in prompt.user
    assert "listen_choose" in prompt.user
    assert "sentence_tiles" in prompt.user
    assert "Payload" not in prompt.user  # não vaza nome interno
    assert prompt.as_messages()[0]["role"] == "system"


def test_curriculum_and_validation_prompts() -> None:
    outline = curriculum_outline_prompt(
        target_language="fr-FR",
        ui_language="pt-BR",
        level="B2",
        extracted_text="Programme de français",
        source_type="file",
    )
    assert "Programme de français" in outline.user

    blueprint = get_blueprint("A1")
    draft = make_draft(blueprint)
    validate = validation_prompt(
        draft, blueprint, target_language="es-ES", ui_language="pt-BR"
    )
    assert '"overall"' in validate.user
    assert "approved" in validate.user


def test_valid_lesson_passes() -> None:
    blueprint = get_blueprint("A1")
    report = validate_lesson_draft(make_draft(blueprint), blueprint)
    assert report.approved, report.errors
    assert report.checks["volume"] is True
    assert report.checks["skill_balance"] is True


def test_validator_blocks_wrong_volume_and_balance() -> None:
    blueprint = get_blueprint("A1")
    short = validate_lesson_draft(make_draft(blueprint, total=4), blueprint)
    assert not short.approved
    assert short.checks["volume"] is False
    assert any("12" in error for error in short.errors)

    partial = validate_lesson_draft(make_draft(blueprint, total=4), blueprint, partial=True)
    assert partial.approved, partial.errors


def test_validator_blocks_repeated_prompt_and_broken_options() -> None:
    blueprint = get_blueprint("A1")
    draft = make_draft(blueprint)
    first = draft.exercises[0]
    second = draft.exercises[1]
    draft.exercises[1] = second.model_copy(update={"prompt": first.prompt})
    draft.exercises[4] = draft.exercises[4].model_copy(
        update={"options": ["Boa noite", "Até logo", "Obrigado"]}
    )

    report = validate_lesson_draft(draft, blueprint)
    assert not report.approved
    assert any("repetido" in error for error in report.errors)
    assert any("resposta correta não está" in error for error in report.errors)


def test_validator_blocks_repeated_answer_across_lessons() -> None:
    blueprint = get_blueprint("A1")
    draft = make_draft(blueprint)
    seen = {normalize_text(draft.exercises[0].answer): 2}

    report = validate_lesson_draft(draft, blueprint, seen_answers=seen)
    assert not report.approved
    assert report.checks["cross_lesson_repeats"] is False
    assert any("repetido entre lições" in error for error in report.errors)


def test_validator_blocks_missing_audio_and_payload() -> None:
    blueprint = get_blueprint("A1")
    draft = make_draft(blueprint)
    draft.exercises[0] = draft.exercises[0].model_copy(update={"audio_text": None})
    draft.exercises[3] = draft.exercises[3].model_copy(
        update={
            "skill": "writing",
            "type": "sentence_tiles",
            "answer": "Bom dia",
            "options": None,
            "payload": {"tiles": ["dia", "Bom"]},
        }
    )

    report = validate_lesson_draft(draft, blueprint)
    assert not report.approved
    assert any("audio_text" in error for error in report.errors)
    assert any("blocos não formam" in error for error in report.errors)


def test_validator_enforces_level_word_limit() -> None:
    zero = get_blueprint("ZERO")
    draft = make_draft(zero)
    draft.exercises[0] = draft.exercises[0].model_copy(
        update={"answer": "uma frase muito longa para quem não sabe nada ainda"}
    )
    report = validate_lesson_draft(draft, zero)
    assert not report.approved
    assert any("limite do nível ZERO" in error for error in report.errors)


def test_validator_requires_curriculum_references() -> None:
    blueprint = get_blueprint("A2")
    report = validate_lesson_draft(
        make_draft(blueprint), blueprint, require_curriculum_refs=True
    )
    assert not report.approved
    assert report.checks["curriculum_refs"] is False


def test_program_plan_validation() -> None:
    blueprint = get_blueprint("B2")
    ok = validate_program_plan(make_plan(blueprint), blueprint)
    assert ok.approved, ok.errors

    grounded = validate_program_plan(
        make_plan(blueprint, mode="curriculum"),
        blueprint,
        require_curriculum_refs=True,
    )
    assert grounded.approved, grounded.errors

    wrong_mode = validate_program_plan(make_plan(blueprint, mode="curriculum"), blueprint)
    assert not wrong_mode.approved

    duplicate = make_plan(blueprint)
    duplicate.units[1] = duplicate.units[1].model_copy(update={"slug": duplicate.units[0].slug})
    assert not validate_program_plan(duplicate, blueprint).approved
