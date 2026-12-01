"""Valores compartilhados por modelos, esquemas e migrações.

Manter os domínios aqui evita divergência entre o `CHECK` do MySQL, os tipos
do Pydantic e a lógica de geração.
"""

from __future__ import annotations

# CEFR + o nível pré-CEFR "Não sei nada!".
LEVELS: tuple[str, ...] = ("ZERO", "A1", "A2", "B1", "B2", "C1", "C2")

# Habilidades da home: Fala, Escuta, Escrita e Testes.
EXERCISE_SKILLS: tuple[str, ...] = ("speaking", "listening", "writing", "testing")

# `type` é o subtipo do exercício dentro de uma habilidade.
EXERCISE_TYPES: tuple[str, ...] = (
    # Fala
    "read_aloud",
    "repeat_after",
    "answer_spoken",
    # Escuta
    "listen_choose",
    "listen_type",
    "dictation",
    # Escrita
    "sentence_tiles",
    "translate_write",
    "fill_blank",
    "order_words",
    # Testes
    "flashcard",
    "multiple_choice",
    "matching",
    "image_naming",
    "quiz",
    # Legado do seed: mantido para não invalidar conteúdo existente.
    "translation",
)

# Subdivisão usada pelo gerador e pelo validador: cada habilidade só aceita
# os subtipos que o player sabe renderizar.
SKILL_EXERCISE_TYPES: dict[str, tuple[str, ...]] = {
    "speaking": ("read_aloud", "repeat_after", "answer_spoken"),
    "listening": ("listen_choose", "listen_type", "dictation"),
    "writing": ("sentence_tiles", "translate_write", "fill_blank", "order_words"),
    "testing": (
        "flashcard",
        "multiple_choice",
        "matching",
        "image_naming",
        "quiz",
        "translation",
    ),
}

EXERCISE_TYPE_TO_SKILL: dict[str, str] = {
    exercise_type: skill
    for skill, types in SKILL_EXERCISE_TYPES.items()
    for exercise_type in types
}

PROGRAM_MODES: tuple[str, ...] = ("standard", "curriculum")

PROGRAM_STATUSES: tuple[str, ...] = (
    "queued",
    "planning",
    "generating",
    "validating",
    "ready",
    "partial",
    "failed",
    "cancelled",
)

CURRICULUM_SOURCE_TYPES: tuple[str, ...] = ("file", "text", "url")
