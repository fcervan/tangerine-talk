"""Pontuação determinística: comparação de texto e nota por palavra."""

from __future__ import annotations

import pytest

from app.tutor.scoring import (
    WORD_MISSING,
    WORD_OK,
    answers_equivalent,
    compare_text,
    normalize,
    score_words,
)


def test_normalize_ignora_caixa_acentos_e_pontuacao() -> None:
    assert normalize("Olá, mundo!") == "ola mundo"
    assert normalize("  Me   llamo   Ana. ") == "me llamo ana"
    assert normalize("MAÑANA") == "manana"


@pytest.mark.parametrize(
    ("expected", "answer"),
    [
        ("Me llamo Ana", "me llamo ana"),
        ("Me llamo Ana.", "Me llamo Ana!"),
        ("mañana", "manana"),
        ("Buenos días", "  buenos   dias  "),
    ],
)
def test_compare_text_aceita_variacoes(expected: str, answer: str) -> None:
    assert compare_text(expected, answer)


@pytest.mark.parametrize(
    ("expected", "answer"),
    [
        ("Me llamo Ana", "Me llamo Carlos"),
        ("Buenos días", "Buenas noches"),
        ("perro", "gato"),
    ],
)
def test_compare_text_reprova_respostas_diferentes(expected: str, answer: str) -> None:
    assert not compare_text(expected, answer)


def test_compare_text_com_resposta_vazia() -> None:
    assert not compare_text("Me llamo Ana", "   ")


def test_score_perfeito() -> None:
    result = score_words("Me llamo Ana", "Me llamo Ana")
    assert result.score == 100
    assert result.matched == 3
    assert [word.status for word in result.words] == [WORD_OK] * 3


def test_score_ignora_caixa_e_acentos() -> None:
    result = score_words("Mañana es lunes", "mañana es LUNES")
    assert result.score == 100


def test_palavra_ausente_conta_como_faltando() -> None:
    result = score_words("Me llamo Ana", "Me Ana")
    assert result.missing == 1
    assert result.score < 100
    assert any(word.status == WORD_MISSING for word in result.words)


def test_palavra_errada_conta_como_errada() -> None:
    result = score_words("Me llamo Ana", "Me llamo Carlos")
    assert result.wrong == 1
    assert result.score < 100


def test_erro_pequeno_vale_quase_certo() -> None:
    """Uma letra trocada numa palavra longa não zera o aluno."""
    result = score_words("presentacion", "presentasion")
    assert result.close == 1
    assert result.score == 50


def test_palavra_curta_exige_exatidao() -> None:
    """`casa` e `caso` são palavras diferentes: uma letra fora conta como erro."""
    result = score_words("sol", "sou")
    assert result.wrong == 1
    assert result.score == 0


def test_palavra_extra_aparece_mas_nao_derruba_a_nota() -> None:
    result = score_words("Me llamo Ana", "Me llamo Ana por favor")
    assert result.extra == 2
    assert result.score == 100


def test_texto_vazio_da_nota_zero() -> None:
    result = score_words("Me llamo Ana", "")
    assert result.score == 0
    assert result.missing == 3


def test_frase_vazia_nao_quebra() -> None:
    result = score_words("", "qualquer coisa")
    assert result.score == 0
    assert result.words == ()


def test_silabas_dao_dica_de_pronuncia() -> None:
    from app.tutor.scoring import split_syllables

    assert split_syllables("cómo") == ("có", "mo")
    assert split_syllables("estación") == ("es", "ta", "ción")
    assert split_syllables("carro") == ("car", "ro")
    assert split_syllables("machado") == ("ma", "cha", "do")
    assert split_syllables("gracias") == ("gra", "cias")
    # Sem vogais latinas (CJK): a palavra fica inteira.
    assert split_syllables("こんにちは") == ("こんにちは",)


def test_pontuacao_por_palavra_distingue_certo_quase_e_errado() -> None:
    from app.tutor.scoring import WORD_CLOSE, WORD_WRONG, score_words

    result = score_words("buongiorno", "buongiorne")
    [word] = result.words
    assert word.status == WORD_CLOSE
    assert 75 <= word.score < 100
    assert word.syllables == ("buon", "gior", "no")

    wrong = score_words("hola", "gato")
    assert wrong.words[0].status == WORD_WRONG
    assert wrong.words[0].score < 40


def test_ipa_segue_o_idioma_e_degrada_sem_suporte() -> None:
    from app.tutor.phonemes import ipa

    result = ipa("Buenos días", "es-ES")
    assert result
    assert any(char in result for char in "ˈβð")
    # Idioma sem mapeamento: sem IPA, sem erro.
    assert ipa("hola", "xx-XX") is None


@pytest.mark.parametrize(
    ("expected", "answer", "language"),
    [
        ("What's your name?", "What is your name?", "en-US"),
        ("What is your name?", "What's your name?", "en-US"),
        ("I don't know", "I do not know", "en"),
        ("She's here", "She is here", "en-US"),
        # "he's" também pode ser "he has": as duas variantes valem.
        ("He's finished", "He has finished", "en"),
    ],
)
def test_answers_equivalent_expande_contracoes(
    expected: str, answer: str, language: str
) -> None:
    assert answers_equivalent(expected, answer, language)


@pytest.mark.parametrize(
    ("expected", "answer"),
    [
        # Expandir não pode aceitar uma resposta com outro sentido.
        ("What's your name?", "What is her name?"),
        ("I'm happy", "I am sad"),
        ("Me llamo Ana", "Me llamo Carlos"),
    ],
)
def test_answers_equivalent_reprova_sentido_diferente(expected: str, answer: str) -> None:
    assert not answers_equivalent(expected, answer, "en-US")


def test_answers_equivalent_sem_idioma_nao_expande() -> None:
    # Sem idioma, a comparação é a de sempre (não inventa equivalência).
    assert not answers_equivalent("What's your name?", "What is your name?")
    assert answers_equivalent("Me llamo Ana.", "me llamo ana")
