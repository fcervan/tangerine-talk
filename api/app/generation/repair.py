"""Reparo determinístico das lições geradas.

O modelo erra em detalhes mecânicos com frequência: blocos que não formam a
resposta, `answer_normalized` faltando, áudio sem o texto, alternativas
curtas demais. Descartar a lição inteira por isso é desperdício — cada erro
mecânico tem uma correção obvia e segura, aplicada aqui **sem** chamar o
modelo de novo.

O que fica para o modelo (nova chamada) é o que exige juízo: enunciado
repetido, resposta longa demais para o nível, enunciado vazio.
"""

from __future__ import annotations

from .schemas import ExerciseDraft, ItemDraft, LessonDraft
from .validator import normalize_text

TILE_TYPES = frozenset({"sentence_tiles", "order_words"})
OPTION_TYPES = frozenset({"multiple_choice", "listen_choose", "quiz"})
AUDIO_TYPES = frozenset({"listen_choose", "listen_type", "dictation"})
SPEAKING_TYPES = frozenset({"read_aloud", "repeat_after", "answer_spoken"})

# Quantos pares o `matching` leva no máximo.
MAX_MATCHING_PAIRS = 4


def _tiles_from_answer(answer: str) -> list[str]:
    return [word for word in answer.split() if word]


def _valid_options(exercise: ExerciseDraft) -> bool:
    options = exercise.options or []
    if len(options) < 3:
        return False
    if len({normalize_text(option) for option in options}) != len(options):
        return False
    return any(normalize_text(option) == normalize_text(exercise.answer) for option in options)


def _repair_options(exercise: ExerciseDraft, fixes: list[str]) -> None:
    """Alternativas curtas ou sem a resposta correta viram tipo simples.

    `listen_choose` → `listen_type` (mesma habilidade, mesma frase falada);
    `multiple_choice`/`quiz` → `flashcard` (mesma habilidade, resposta livre).
    """
    if _valid_options(exercise):
        return
    if exercise.type == "listen_choose":
        exercise.type = "listen_type"
        exercise.options = None
        fixes.append("listen_choose → listen_type (alternativas inválidas)")
    elif exercise.type in {"multiple_choice", "quiz"}:
        exercise.type = "flashcard"
        exercise.options = None
        fixes.append(f"{exercise.type} → flashcard (alternativas inválidas)")


def _repair_tiles(exercise: ExerciseDraft, fixes: list[str]) -> None:
    """Os blocos são as palavras da resposta, na ordem correta."""
    tiles = exercise.payload.get("tiles")
    expected = _tiles_from_answer(exercise.answer)
    valid = (
        isinstance(tiles, list)
        and len(tiles) >= 2
        and all(isinstance(tile, str) and tile.strip() for tile in tiles)
        and normalize_text(" ".join(str(tile) for tile in tiles))
        == normalize_text(exercise.answer)
    )
    if valid:
        return
    if len(expected) >= 2:
        exercise.payload["tiles"] = expected
        fixes.append(f"{exercise.type}: blocos refeitos a partir da resposta")


def _repair_matching(exercise: ExerciseDraft, items: list[ItemDraft], fixes: list[str]) -> None:
    """Pares de tradução saem do vocabulário da própria lição."""
    pairs = exercise.payload.get("pairs")
    valid = (
        isinstance(pairs, list)
        and len(pairs) >= 2
        and all(
            isinstance(pair, dict) and pair.get("left") and pair.get("right")
            for pair in pairs
        )
    )
    if not valid:
        usable = [
            {"left": item.front_text, "right": item.gloss}
            for item in items
            if item.front_text.strip() and item.gloss.strip()
        ]
        if len(usable) < 2:
            return
        pairs = usable[:MAX_MATCHING_PAIRS]
        exercise.payload["pairs"] = pairs
        fixes.append("matching: pares montados com o vocabulário da lição")

    if not isinstance(pairs, list):
        return

    # A resposta do `matching` é a própria sequência de pares (formato
    # compacto: o aluno liga os pares, não digita a chave).
    if not exercise.answer.strip():
        exercise.answer = ", ".join(
            f"{pair['left']}={pair['right']}" for pair in pairs
        )
        fixes.append("matching: resposta montada a partir dos pares")


def repair_exercise(exercise: ExerciseDraft, items: list[ItemDraft]) -> list[str]:
    """Corrige o que é mecânico e devolve a lista de correções aplicadas."""
    fixes: list[str] = []
    payload = exercise.payload

    # Resposta vazia: recupera do próprio exercício quando dá.
    if not exercise.answer.strip():
        expected = payload.get("expected")
        audio = exercise.audio_text or ""
        if isinstance(expected, str) and expected.strip():
            exercise.answer = expected.strip()
            fixes.append("answer preenchido a partir de payload.expected")
        elif audio.strip():
            exercise.answer = audio.strip()
            fixes.append("answer preenchido a partir de audio_text")

    if exercise.type in OPTION_TYPES:
        _repair_options(exercise, fixes)
    if exercise.type == "image_naming" and not (exercise.image_prompt or "").strip():
        # Sem descrição em inglês não há imagem: vira pergunta de vocabulário.
        exercise.type = "flashcard"
        fixes.append("image_naming → flashcard (sem image_prompt)")

    # O reparo de `payload` vem depois da troca de tipo: assim o tipo novo
    # (`listen_type`, por exemplo) já recebe o campo que precisa.
    if exercise.type in TILE_TYPES:
        _repair_tiles(exercise, fixes)
    if exercise.type == "matching":
        _repair_matching(exercise, items, fixes)
    if exercise.type in {"dictation", "listen_type"} and exercise.answer.strip():
        payload["answer_normalized"] = normalize_text(exercise.answer)
        fixes.append(f"{exercise.type}: answer_normalized recalculado")
    if exercise.type in SPEAKING_TYPES and exercise.answer.strip():
        if not str(payload.get("expected") or "").strip():
            payload["expected"] = exercise.answer
            fixes.append(f"{exercise.type}: payload.expected preenchido")
        if not isinstance(payload.get("min_score"), int) or not (
            0 <= payload["min_score"] <= 100
        ):
            payload["min_score"] = 60
            fixes.append(f"{exercise.type}: payload.min_score ajustado")
    if (
        exercise.type in AUDIO_TYPES
        and not (exercise.audio_text or "").strip()
        and exercise.answer.strip()
    ):
        exercise.audio_text = exercise.answer
        fixes.append(f"{exercise.type}: audio_text preenchido com a resposta")

    return fixes


def repair_lesson_draft(draft: LessonDraft) -> list[str]:
    """Aplica o reparo em toda a lição e devolve o que foi corrigido."""
    fixes: list[str] = []

    # Item sem texto ou sem glossa não pode ser gravado: fora.
    usable_items = [
        item for item in draft.items if item.front_text.strip() and item.gloss.strip()
    ]
    if len(usable_items) != len(draft.items):
        fixes.append(f"{len(draft.items) - len(usable_items)} item(ns) vazio(s) removido(s)")
        draft.items = usable_items

    for exercise in draft.exercises:
        for fix in repair_exercise(exercise, draft.items):
            fixes.append(f"{exercise.type}: {fix}")
    return fixes
