"""Motor de conteúdo personalizado: blueprints, prompts e validação.

O pacote é puro (sem banco) para poder ser testado e reutilizado pelo worker
de geração. A persistência fica nas rotas/serviços que consomem estes dados.
"""

from .blueprints import (
    LevelBlueprint,
    SkillMix,
    UnitBlueprint,
    all_blueprints,
    get_blueprint,
    script_profile,
)
from .prompts import (
    curriculum_outline_prompt,
    lesson_generation_prompt,
    program_plan_prompt,
    validation_prompt,
)
from .schemas import LessonDraft, ProgramPlan
from .validator import ValidationReport, validate_lesson_draft, validate_program_plan

__all__ = [
    "LessonDraft",
    "LevelBlueprint",
    "ProgramPlan",
    "SkillMix",
    "UnitBlueprint",
    "ValidationReport",
    "all_blueprints",
    "curriculum_outline_prompt",
    "get_blueprint",
    "lesson_generation_prompt",
    "program_plan_prompt",
    "script_profile",
    "validate_lesson_draft",
    "validate_program_plan",
    "validation_prompt",
]
