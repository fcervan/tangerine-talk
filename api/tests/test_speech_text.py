from __future__ import annotations

from app.providers.speech_text import spoken_text_for_tts


def test_telefone_continuo_vira_digitos_separados() -> None:
    assert (
        spoken_text_for_tts("My phone is 11993774082")
        == "My phone is 1 1 9 9 3 7 7 4 0 8 2"
    )


def test_varios_numeros_longos_no_mesmo_texto() -> None:
    assert (
        spoken_text_for_tts("Call 11993774082 or 5511987654321")
        == "Call 1 1 9 9 3 7 7 4 0 8 2 or 5 5 1 1 9 8 7 6 5 4 3 2 1"
    )


def test_numeros_comuns_ficam_intactos() -> None:
    text = "Em 2026 custa R$ 1.000,00, são 50 reais, 3.14 e 10:30 em 2026-12-29."
    assert spoken_text_for_tts(text) == text


def test_telefone_formatado_com_parenteses_e_hifen() -> None:
    assert (
        spoken_text_for_tts("Ligue (11) 99377-4082")
        == "Ligue 1 1 9 9 3 7 7 4 0 8 2"
    )


def test_telefone_formatado_com_codigo_do_pais() -> None:
    assert (
        spoken_text_for_tts("+55 11 99377-4082")
        == "+5 5 1 1 9 9 3 7 7 4 0 8 2"
    )


def test_telefone_formatado_americano() -> None:
    assert (
        spoken_text_for_tts("Call 555-123-4567")
        == "Call 5 5 5 1 2 3 4 5 6 7"
    )


def test_telefone_com_mais_sem_espacos() -> None:
    assert (
        spoken_text_for_tts("+5511993774082")
        == "+5 5 1 1 9 9 3 7 7 4 0 8 2"
    )


def test_texto_vazio_continua_vazio() -> None:
    assert spoken_text_for_tts("") == ""
