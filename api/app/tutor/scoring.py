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
_APOSTROPHES = re.compile(r"[\u2018\u2019\u02bc`]")
_CONTRACTION_TOKEN = re.compile(r"[a-z]+(?:'[a-z]+)+")

# Contrações comuns no idioma estudado. A expansão é feita antes de remover a
# pontuação: sem isso, "what's" vira "whats" e nunca é igual a "what is".
# Algumas contrações têm dois sentidos ("he's" = "he is"/"he has"); as duas
# formas viram variantes aceitas, e o juiz semântico resolve o contexto.
_CONTRACTIONS: dict[str, dict[str, tuple[str, ...]]] = {
    "en": {
        "what's": ("what is", "what has"),
        "that's": ("that is", "that has"),
        "there's": ("there is", "there has"),
        "here's": ("here is",),
        "who's": ("who is", "who has"),
        "where's": ("where is",),
        "when's": ("when is",),
        "why's": ("why is",),
        "how's": ("how is",),
        "i'm": ("i am",),
        "i've": ("i have",),
        "i'll": ("i will",),
        "i'd": ("i would", "i had"),
        "you're": ("you are",),
        "you've": ("you have",),
        "you'll": ("you will",),
        "you'd": ("you would", "you had"),
        "he's": ("he is", "he has"),
        "she's": ("she is", "she has"),
        "it's": ("it is", "it has"),
        "we're": ("we are",),
        "we've": ("we have",),
        "we'll": ("we will",),
        "we'd": ("we would", "we had"),
        "they're": ("they are",),
        "they've": ("they have",),
        "they'll": ("they will",),
        "they'd": ("they would", "they had"),
        "isn't": ("is not",),
        "aren't": ("are not",),
        "wasn't": ("was not",),
        "weren't": ("were not",),
        "don't": ("do not",),
        "doesn't": ("does not",),
        "didn't": ("did not",),
        "haven't": ("have not",),
        "hasn't": ("has not",),
        "hadn't": ("had not",),
        "can't": ("cannot", "can not"),
        "couldn't": ("could not",),
        "won't": ("will not",),
        "wouldn't": ("would not",),
        "shouldn't": ("should not",),
        "mustn't": ("must not",),
        "needn't": ("need not",),
        "let's": ("let us",),
    },
}
_MAX_VARIANTS = 32


def _expand_contractions(text: str, language: str = "") -> list[str]:
    """Expande contrações do idioma em todas as variantes equivalentes.

    Recebe o texto já em minúsculas (ou não — `casefold` é feito aqui) e devolve
    até `_MAX_VARIANTS` versões. Idiomas sem mapa devolvem o texto original.
    """
    base = language.split("-", 1)[0].lower()
    mapping = _CONTRACTIONS.get(base)
    lowered = _APOSTROPHES.sub("'", strip_accents(text.casefold()))
    if not mapping:
        return [lowered]

    variants = [lowered]
    for _ in range(6):
        changed = False
        next_variants: list[str] = []
        for value in variants:
            match = _CONTRACTION_TOKEN.search(value)
            if match is None:
                next_variants.append(value)
                continue
            changed = True
            options = mapping.get(match.group(0), (match.group(0),))
            for option in options:
                next_variants.append(
                    value[: match.start()] + option + value[match.end() :]
                )
            if len(next_variants) >= _MAX_VARIANTS:
                break
        variants = next_variants[:_MAX_VARIANTS]
        if not changed:
            break
    return variants


def answers_equivalent(expected: str, answer: str, language: str = "") -> bool:
    """As respostas são equivalentes, mesmo com contrações diferentes?

    Ex.: `What's your name?` e `What is your name?` são a mesma resposta em
    inglês. A expansão é conservadora: só cobre contrações cadastradas.
    """
    expected_variants = _expand_contractions(expected, language)
    answer_variants = _expand_contractions(answer, language)
    expected_normalized = {normalize(value) for value in expected_variants}
    return any(normalize(value) in expected_normalized for value in answer_variants)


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
    # 0–100: quão perto a palavra ouvida ficou da esperada.
    score: int = 0
    # Sílabas da palavra esperada (dica de pronúncia).
    syllables: tuple[str, ...] = ()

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


_VOWELS = frozenset("aeiouyáéíóúâêôãõàèìòùäëïöü")
# Encontros que ficam juntos no início da sílaba seguinte (ma-cha-do, fi-lho).
_ONSET_DIGRAPHS = frozenset({"ch", "lh", "nh", "qu", "gu"})
# Encontros que se separam entre as sílabas (car-ro, pas-so, nas-cer).
_SPLIT_DIGRAPHS = frozenset({"rr", "ss", "sc"})


def split_syllables(word: str) -> tuple[str, ...]:
    """Separa uma palavra em sílabas (heurística para escrita latina).

    Não é transcrição fonética: serve de dica visual na correção da pronúncia.
    Escritas sem vogais latinas (CJK, por exemplo) ficam inteiras.
    """
    text = word.strip()
    if not text or not any(char.lower() in _VOWELS for char in text):
        return (text,) if text else ()

    syllables: list[str] = []
    current = ""
    index = 0
    while index < len(text):
        char = text[index]
        current += char
        if char.lower() not in _VOWELS:
            index += 1
            continue
        # Grupo vocálico inteiro (ditongo/hiato) fica junto.
        while index + 1 < len(text) and text[index + 1].lower() in _VOWELS:
            index += 1
            current += text[index]
        # Consoantes depois da vogal.
        following = index + 1
        consonants = ""
        while following < len(text) and text[following].lower() not in _VOWELS:
            consonants += text[following]
            following += 1
        if following >= len(text) or not consonants:
            index += 1
            continue
        pair = consonants[:2].lower()
        if len(consonants) == 1 or pair in _ONSET_DIGRAPHS:
            # Uma consoante (ou dígrafo de ataque) abre a sílaba seguinte.
            syllables.append(current)
            current = ""
        else:
            # Cluster de consoantes: a primeira fecha a sílaba (car-ro, pas-so).
            keep = 1
            current += consonants[:keep]
            syllables.append(current)
            current = ""
            index += keep
        index += 1

    if current:
        syllables.append(current)
    return tuple(syllables)


def _word_score(expected: str, heard: str | None, status: str) -> int:
    if heard is None:
        return 0
    if status == WORD_OK:
        return 100
    ratio = difflib.SequenceMatcher(None, expected, heard).ratio()
    return max(0, min(100, int(round(ratio * 100))))


def _word_result(
    expected: str | None, heard: str | None, status: str
) -> WordResult:
    return WordResult(
        expected,
        heard,
        status,
        score=_word_score(expected, heard, status) if expected else 0,
        syllables=split_syllables(expected) if expected else (),
    )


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
                    _word_result(expected_words[i1 + offset], heard_words[j1 + offset], WORD_OK)
                )
                earned += 1.0
            continue
        if tag == "delete":
            for offset in range(i2 - i1):
                results.append(_word_result(expected_words[i1 + offset], None, WORD_MISSING))
            continue
        if tag == "insert":
            for offset in range(j2 - j1):
                results.append(_word_result(None, heard_words[j1 + offset], WORD_EXTRA))
            continue
        # `replace`: as palavras divergem. Alinhar na ordem e comparar uma a uma.
        expected_slice = expected_words[i1:i2]
        heard_slice = heard_words[j1:j2]
        pairs = max(len(expected_slice), len(heard_slice))
        for offset in range(pairs):
            expected_word = expected_slice[offset] if offset < len(expected_slice) else None
            heard_word = heard_slice[offset] if offset < len(heard_slice) else None
            if expected_word is None:
                results.append(_word_result(None, heard_word, WORD_EXTRA))
                continue
            if heard_word is None:
                results.append(_word_result(expected_word, None, WORD_MISSING))
                continue
            if expected_word == heard_word:
                results.append(_word_result(expected_word, heard_word, WORD_OK))
                earned += 1.0
            elif _is_close(expected_word, heard_word):
                results.append(_word_result(expected_word, heard_word, WORD_CLOSE))
                earned += 0.5
            else:
                results.append(_word_result(expected_word, heard_word, WORD_WRONG))

    score = int(round(100 * earned / len(expected_words)))
    return PronunciationScore(score=max(0, min(100, score)), words=tuple(results))
