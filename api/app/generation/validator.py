"""Validador determinístico da geração.

Roda antes do LLM-as-judge e barra o que é objetivo: contagem por habilidade,
tipo compatível, opções, áudio, payload obrigatório, duplicatas e citações do
currículo. O que sobra (qualidade, nível, naturalidade) fica para o judge.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass, field

from ..models.constants import SKILL_EXERCISE_TYPES
from .blueprints import LevelBlueprint
from .schemas import ExerciseDraft, LessonDraft, ProgramPlan

# Tamanho máximo da resposta avaliada, em palavras, por nível.
MAX_ANSWER_WORDS: dict[str, int] = {
    "ZERO": 6,
    "A1": 10,
    "A2": 14,
    "B1": 20,
    "B2": 28,
    "C1": 40,
    "C2": 60,
}

# Quantas vezes a mesma resposta pode aparecer no programa antes de o
# validador reprovar a lição. Revisão fica fora da contagem.
MAX_PROGRAM_REPEATS = 2

# Subtipos que precisam de alternativas e de áudio.
OPTION_TYPES = frozenset({"multiple_choice", "listen_choose", "quiz"})
AUDIO_TYPES = frozenset({"listen_choose", "listen_type", "dictation"})
SPEAKING_TYPES = frozenset({"read_aloud", "repeat_after", "answer_spoken"})

_PUNCTUATION_RE = re.compile(r"[^\w\s]", re.UNICODE)
_SPACES_RE = re.compile(r"\s+")


def normalize_text(value: str) -> str:
    """Minúsculas, sem acento e sem pontuação — só para comparar."""

    decomposed = unicodedata.normalize("NFKD", value.casefold())
    without_accents = "".join(char for char in decomposed if not unicodedata.combining(char))
    return _SPACES_RE.sub(" ", _PUNCTUATION_RE.sub(" ", without_accents)).strip()


@dataclass(frozen=True)
class ValidationReport:
    errors: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    checks: dict[str, bool] = field(default_factory=dict)

    @property
    def approved(self) -> bool:
        return not self.errors

    def as_dict(self) -> dict[str, object]:
        return {
            "approved": self.approved,
            "errors": list(self.errors),
            "warnings": list(self.warnings),
            "checks": self.checks,
        }


def _option_matches(option: str, answer: str) -> bool:
    return normalize_text(option) == normalize_text(answer)


def _payload_list(payload: dict[str, object], key: str) -> list[object]:
    value = payload.get(key)
    return value if isinstance(value, list) else []


def _check_payload(exercise: ExerciseDraft) -> list[str]:
    errors: list[str] = []
    payload = exercise.payload or {}

    if exercise.type in {"sentence_tiles", "order_words"}:
        tiles = _payload_list(payload, "tiles")
        if len(tiles) < 2 or not all(isinstance(tile, str) and tile.strip() for tile in tiles):
            errors.append(f"{exercise.type}: `payload.tiles` precisa de 2 ou mais blocos de texto.")
        elif normalize_text(" ".join(str(tile) for tile in tiles)) != normalize_text(
            exercise.answer
        ):
            errors.append(
                f"{exercise.type}: os blocos não formam a resposta esperada "
                f"({exercise.answer!r})."
            )

    if exercise.type == "matching":
        pairs = _payload_list(payload, "pairs")
        if len(pairs) < 2:
            errors.append("matching: `payload.pairs` precisa de 2 ou mais pares.")
        else:
            for index, pair in enumerate(pairs):
                if not isinstance(pair, dict) or not pair.get("left") or not pair.get("right"):
                    errors.append(f"matching: par {index + 1} sem `left`/`right`.")
                    break

    if exercise.type in {"dictation", "listen_type"}:
        normalized = payload.get("answer_normalized")
        if not isinstance(normalized, str) or not normalized.strip():
            errors.append(
                f"{exercise.type}: falta `payload.answer_normalized` para "
                "comparação tolerante."
            )

    if exercise.type in SPEAKING_TYPES:
        expected = payload.get("expected")
        if not isinstance(expected, str) or not expected.strip():
            errors.append(f"{exercise.type}: falta `payload.expected` com a transcrição.")
        min_score = payload.get("min_score")
        if min_score is not None and not (
            isinstance(min_score, int) and 0 <= min_score <= 100
        ):
            errors.append(f"{exercise.type}: `payload.min_score` precisa estar entre 0 e 100.")

    if exercise.type == "image_naming" and not (exercise.image_prompt or "").strip():
        errors.append("image_naming: falta `image_prompt` em inglês.")

    return errors


def _check_exercise(
    exercise: ExerciseDraft,
    *,
    blueprint: LevelBlueprint,
    index: int,
    seen_prompts: dict[str, int],
) -> list[str]:
    errors: list[str] = []
    label = f"exercício {index + 1} ({exercise.skill}/{exercise.type})"

    allowed = SKILL_EXERCISE_TYPES.get(exercise.skill, ())
    if exercise.type not in allowed:
        errors.append(f"{label}: tipo incompatível com a habilidade.")

    if not exercise.prompt.strip():
        errors.append(f"{label}: enunciado vazio.")
    if not exercise.answer.strip():
        errors.append(f"{label}: resposta vazia.")

    normalized_prompt = normalize_text(exercise.prompt)
    if normalized_prompt in seen_prompts:
        errors.append(
            f"{label}: enunciado repetido com o exercício {seen_prompts[normalized_prompt] + 1}."
        )
    else:
        seen_prompts[normalized_prompt] = index

    if exercise.type in OPTION_TYPES:
        options = exercise.options or []
        if len(options) < 3:
            errors.append(f"{label}: precisa de 3 ou mais alternativas.")
        if len({normalize_text(option) for option in options}) != len(options):
            errors.append(f"{label}: alternativas duplicadas.")
        if options and not any(_option_matches(option, exercise.answer) for option in options):
            errors.append(f"{label}: a resposta correta não está entre as alternativas.")

    if exercise.type in AUDIO_TYPES and not (exercise.audio_text or "").strip():
        errors.append(f"{label}: falta `audio_text` para o áudio da escuta.")

    if exercise.type in SPEAKING_TYPES and not (exercise.audio_text or "").strip():
        errors.append(f"{label}: falta `audio_text` com o modelo de pronúncia.")

    errors.extend(f"{label}: {message}" for message in _check_payload(exercise))

    # O limite de palavras vale para o que o aluno **digita**. No `matching` o
    # aluno liga pares, não escreve a resposta: a chave pode ter vários pares.
    max_words = MAX_ANSWER_WORDS.get(blueprint.level, 20)
    word_count = len(exercise.answer.split())
    if exercise.type != "matching" and word_count > max_words:
        errors.append(
            f"{label}: resposta com {word_count} palavras; o limite do nível "
            f"{blueprint.level} é {max_words}."
        )

    return errors


def validate_lesson_draft(
    draft: LessonDraft,
    blueprint: LevelBlueprint,
    *,
    require_curriculum_refs: bool = False,
    partial: bool = False,
    seen_answers: Mapping[str, int] | None = None,
) -> ValidationReport:
    """Valida uma lição inteira (ou um lote parcial de exercícios).

    `seen_answers` é a contagem do vocabulário já usado em outras lições do
    mesmo programa (resposta normalizada → ocorrências). Lições de revisão
    passam `None`.
    """

    errors: list[str] = []
    warnings: list[str] = []
    checks: dict[str, bool] = {}

    total = len(draft.exercises)
    checks["volume"] = total == blueprint.exercises_per_lesson
    if not partial and not checks["volume"]:
        errors.append(
            f"Lição com {total} exercícios; o esperado é {blueprint.exercises_per_lesson}."
        )
    if partial and total == 0:
        errors.append("Lote vazio: nenhum exercício para validar.")

    expected_counts = blueprint.skill_counts()
    counts = draft.skill_counts
    checks["skill_balance"] = all(
        counts.get(skill, 0) == expected for skill, expected in expected_counts.items()
    )
    if not partial and not checks["skill_balance"]:
        detail = ", ".join(
            f"{skill}: {counts.get(skill, 0)}/{expected}"
            for skill, expected in expected_counts.items()
        )
        errors.append(f"Distribuição de habilidades fora do blueprint ({detail}).")

    seen_prompts: dict[str, int] = {}
    for index, exercise in enumerate(draft.exercises):
        errors.extend(
            _check_exercise(
                exercise, blueprint=blueprint, index=index, seen_prompts=seen_prompts
            )
        )

    if require_curriculum_refs:
        checks["curriculum_refs"] = all(
            (exercise.source_ref or "").strip() for exercise in draft.exercises
        )
        if not checks["curriculum_refs"]:
            errors.append(
                "Modo currículo: todo exercício precisa citar `source_ref` do material."
            )
    else:
        checks["curriculum_refs"] = True

    if seen_answers is not None:
        repeated: list[str] = []
        counts_in_draft: dict[str, int] = {}
        for exercise in draft.exercises:
            key = normalize_text(exercise.answer)
            if not key:
                continue
            prior = seen_answers.get(key, 0) + counts_in_draft.get(key, 0)
            if prior >= MAX_PROGRAM_REPEATS:
                repeated.append(
                    f"«{exercise.answer}» já apareceu {MAX_PROGRAM_REPEATS} vezes no programa"
                )
            counts_in_draft[key] = counts_in_draft.get(key, 0) + 1
        checks["cross_lesson_repeats"] = not repeated
        if repeated:
            errors.append(
                "Conteúdo repetido entre lições do programa: " + "; ".join(repeated[:4])
            )
    else:
        checks["cross_lesson_repeats"] = True

    if not draft.items:
        warnings.append("A lição não trouxe itens de vocabulário.")
    checks["items"] = bool(draft.items)

    return ValidationReport(errors=tuple(errors), warnings=tuple(warnings), checks=checks)


def validate_program_plan(
    plan: ProgramPlan,
    blueprint: LevelBlueprint,
    *,
    require_curriculum_refs: bool = False,
) -> ValidationReport:
    """Valida o plano macro antes de gastar chamadas gerando lições."""

    errors: list[str] = []
    warnings: list[str] = []
    checks: dict[str, bool] = {}

    checks["units"] = len(plan.units) == len(blueprint.units)
    if not checks["units"]:
        errors.append(
            f"Plano com {len(plan.units)} unidades; o blueprint pede {len(blueprint.units)}."
        )

    if plan.level != blueprint.level:
        errors.append(f"Nível do plano ({plan.level}) difere do blueprint ({blueprint.level}).")

    expected_mode = "curriculum" if require_curriculum_refs else "standard"
    checks["mode"] = plan.mode == expected_mode
    if not checks["mode"]:
        errors.append(f"Modo {plan.mode!r} inesperado; esperado {expected_mode!r}.")

    slugs = [unit.slug for unit in plan.units]
    checks["unique_slugs"] = len(set(slugs)) == len(slugs)
    if not checks["unique_slugs"]:
        errors.append("Plano com slugs de unidade repetidos.")

    if any(not unit.title.strip() or not unit.goal.strip() for unit in plan.units):
        errors.append("Toda unidade precisa de título e objetivo.")

    if require_curriculum_refs:
        checks["curriculum_refs"] = all((unit.source_ref or "").strip() for unit in plan.units)
        if not checks["curriculum_refs"]:
            errors.append("Modo currículo: toda unidade precisa citar `source_ref`.")
    else:
        checks["curriculum_refs"] = True

    if not plan.summary.strip():
        warnings.append("Plano sem resumo.")

    return ValidationReport(errors=tuple(errors), warnings=tuple(warnings), checks=checks)
