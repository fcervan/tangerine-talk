"""Pontuação determinística das respostas do aluno.

Duas tarefas, sem chamar o modelo (rápido, grátis e determinístico):

1. **comparar texto** com tolerância — acentos, pontuação, caixa e espaços
   extras não devem reprovar ninguém;
2. **dar nota palavra a palavra** na pronúncia, a partir da transcrição do
   STT: o aluno vê exatamente quais palavras acertou e quais errou.

A comparação por palavras alinha as duas sequências (difflib) para tolerar
troca de ordem leve, palavra a mais ou a menos.
"""

from __future__ import annotations

import difflib
import re
import unicodedata
from dataclasses import dataclass

# Situações da palavra comparada.
WORD_OK = "ok"  # identica
WORD_CLOSE = "close"  # quase certa (erro pequeno de letra)
WORD_WRONG = "wrong"  # outra palavra
WORD_MISSING = "missing"  # o aluno não disse
WORD_EXTRA = "extra"  # o aluno disse e não era para dizer

# Abaixo disso a palavra está longe o bastante para contar como errada.
_CLOSE_RATIO = 0.75
# Palavras de 1 a 3 letras: trocar um som muda a palavra, então não há
# "quase certo" — é acerto ou erro.
_MIN_CLOSE_LENGTH = 4

_PUNCTUATION = re.compile(r"[^\w\s]", re.UNICODE)
_SPACES = re.compile(r"\s+")


def strip_accents(text: str) -> str:
    """Remove os diacríticos: `maçã` vira `maca`."""
    decomposed = unicodedata.normalize("NFD", text)
    return "".join(
        char for char in decomposed if unicodedata.category(char) != "Mn"
    )


def normalize(text: str) -> str:
    """Minúsculas, sem acento, sem pontuação e com espaços colapsados."""
    lowered = strip_accents(text.casefold())
    without_punctuation = _PUNCTUATION.sub(" ", lowered)
    return _SPACES.sub(" ", without_punctuation).strip()


def normalize_words(text: str) -> list[str]:
    """Texto normalizado partido em palavras."""
    return normalize(text).split()


def compare_text(expected: str, answer: str) -> bool:
    """As duas textos são iguais ignorando acentos, pontuação e caixa?"""
    normalized_expected = normalize(expected)
    if not normalized_expected:
        return False
    return normalized_expected == normalize(answer)


@dataclass(frozen=True)
class WordResult:
    """Uma palavra da frase esperada, confrontada com o que foi ouvido."""

    expected: str | None
    heard: str | None
    status: str

    @property
    def ok(self) -> bool:
        return self.status in {WORD_OK, WORD_CLOSE}


@dataclass(frozen=True)
class PronunciationScore:
    """Nota da pronúncia (0–100) e o detalhe palavra a palavra."""

    score: int
    words: tuple[WordResult, ...]

    @property
    def matched(self) -> int:
        return sum(1 for word in self.words if word.status == WORD_OK)

    @property
    def close(self) -> int:
        return sum(1 for word in self.words if word.status == WORD_CLOSE)

    @property
    def missing(self) -> int:
        return sum(1 for word in self.words if word.status == WORD_MISSING)

    @property
    def wrong(self) -> int:
        return sum(1 for word in self.words if word.status == WORD_WRONG)

    @property
    def extra(self) -> int:
        return sum(1 for word in self.words if word.status == WORD_EXTRA)


def _is_close(expected: str, heard: str) -> bool:
    """A palavra heard é quase a expected? (erro pequeno de letra)"""
    if expected == heard:
        return True
    if len(expected) < _MIN_CLOSE_LENGTH or len(heard) < _MIN_CLOSE_LENGTH:
        return False
    ratio = difflib.SequenceMatcher(None, expected, heard).ratio()
    return ratio >= _CLOSE_RATIO


def score_words(expected: str, transcript: str) -> PronunciationScore:
    """Compara a frase esperada com a transcrição, palavra a palavra.

    A nota considera o total de palavras esperadas: palavra certa vale 100%,
    quase certa vale metade, errada ou faltando vale zero. Palavras a mais
    são mostradas, mas não derrubam a nota (o aluno pode trocar muletas).
    """
    expected_words = normalize_words(expected)
    heard_words = normalize_words(transcript)
    if not expected_words:
        return PronunciationScore(score=0, words=())

    matcher = difflib.SequenceMatcher(
        a=expected_words, b=heard_words, autojunk=False
    )
    results: list[WordResult] = []
    earned = 0.0

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for offset in range(i2 - i1):
                results.append(
                    WordResult(expected_words[i1 + offset], heard_words[j1 + offset], WORD_OK)
                )
                earned += 1.0
            continue
        if tag == "delete":
            for offset in range(i2 - i1):
                results.append(WordResult(expected_words[i1 + offset], None, WORD_MISSING))
            continue
        if tag == "insert":
            for offset in range(j2 - j1):
                results.append(WordResult(None, heard_words[j1 + offset], WORD_EXTRA))
            continue
        # `replace`: as palavras divergem. Alinhar na ordem e comparar uma a uma.
        expected_slice = expected_words[i1:i2]
        heard_slice = heard_words[j1:j2]
        pairs = max(len(expected_slice), len(heard_slice))
        for offset in range(pairs):
            expected_word = expected_slice[offset] if offset < len(expected_slice) else None
            heard_word = heard_slice[offset] if offset < len(heard_slice) else None
            if expected_word is None:
                results.append(WordResult(None, heard_word, WORD_EXTRA))
                continue
            if heard_word is None:
                results.append(WordResult(expected_word, None, WORD_MISSING))
                continue
            if expected_word == heard_word:
                results.append(WordResult(expected_word, heard_word, WORD_OK))
                earned += 1.0
            elif _is_close(expected_word, heard_word):
                results.append(WordResult(expected_word, heard_word, WORD_CLOSE))
                earned += 0.5
            else:
                results.append(WordResult(expected_word, heard_word, WORD_WRONG))

    score = int(round(100 * earned / len(expected_words)))
    return PronunciationScore(score=max(0, min(100, score)), words=tuple(results))
