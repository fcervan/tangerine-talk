"""Preparo do texto enviado ao TTS sem alterar a transcrição exibida.

Motores de voz leem sequências longas de dígitos como um número cardinal
(`11993774082` vira "eleven billion..."). Telefones e códigos precisam ser
falados dígito a dígito; inserir espaços entre os dígitos força essa leitura
em qualquer provedor, enquanto o texto original continua sendo a transcrição.
"""

from __future__ import annotations

import re

# Sequências contínuas longas: telefone local/sem DDD (8-9), com DDD (10-11)
# e internacionais. Anos (4 dígitos), preços e quantidades curtas ficam iguais.
_DIGIT_RUN = re.compile(r"(?<!\d)\d{7,}(?!\d)")

# Telefones formatados: "(11) 99377-4082", "+55 11 99377-4082",
# "555-123-4567". O callback exige ao menos 9 dígitos para não confundir com
# datas (2026-12-29 tem 8) nem com números pequenos com separador.
_PHONE_FORMATTED = re.compile(
    r"(?<![\d+])"
    r"(?:\+\s*\d{1,3}[\s.-]*)?"
    r"(?:\(\s*\d{2,4}\s*\)[\s.-]*|\d{2,4}[\s.-]+)?"
    r"\d{3,5}[\s.-]+\d{3,5}(?:[\s.-]+\d{2,4})?"
    r"(?!\d)"
)


def _format_phone(match: re.Match[str]) -> str:
    raw = match.group(0)
    digits = re.sub(r"\D", "", raw)
    if len(digits) < 9:
        return raw
    prefix = "+" if raw.lstrip().startswith("+") else ""
    return prefix + " ".join(digits)


def spoken_text_for_tts(text: str) -> str:
    """Devolve o texto que o motor deve falar (transcrição não muda)."""
    if not text:
        return text
    formatted = _PHONE_FORMATTED.sub(_format_phone, text)
    return _DIGIT_RUN.sub(lambda match: " ".join(match.group(0)), formatted)
