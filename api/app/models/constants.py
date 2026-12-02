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
    # Legado do seed: mantido para não invalidar conteúdo existente. A
    # habilidade está em `EXERCISE_TYPE_TO_SKILL` (escrita).
    "translation",
)

# Subdivisão usada pelo **gerador** e pelo validador: cada habilidade só
# aceita os subtipos que o modelo pode produzir e que o player sabe
# renderizar. `translation` fica de fora de propósito — é tipo legado do
# seed oficial (o player o renderiza como escrita, em
# `EXERCISE_TYPE_TO_SKILL`) e o gerador produz `translate_write`.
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
    ),
}

# Tipos legados do seed oficial que o gerador não produz. O aluno os
# responde **escrevendo**, então a habilidade é `writing`.
LEGACY_EXERCISE_TYPE_SKILLS: dict[str, str] = {
    "translation": "writing",
}

# Mapa canônico **tipo → habilidade no player**. Serve para o seed gravar o
# `skill` do exercício oficial, para o player saber onde renderizar e para a
# tentativa avançar a missão da habilidade. Inclui os tipos do gerador e os
# legados do seed.
EXERCISE_TYPE_TO_SKILL: dict[str, str] = {
    **{
        exercise_type: skill
        for skill, types in SKILL_EXERCISE_TYPES.items()
        for exercise_type in types
    },
    **LEGACY_EXERCISE_TYPE_SKILLS,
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
