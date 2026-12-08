"""Transcrição fonética (IPA) para a correção de pronúncia.

Usa o `espeak-ng` que vem com o Kokoro (`phonemizer` + `espeakng-loader`). O
resultado é uma dica para o aluno; se a biblioteca ou o idioma não estiverem
disponíveis, devolve `None` em vez de derrubar o tutor.
"""

from __future__ import annotations

import logging
from functools import lru_cache

logger = logging.getLogger(__name__)

# Códigos do espeak-ng por idioma base do produto.
_ESPEAK_LANGUAGES = {
    "es": "es",
    "pt": "pt-br",
    "it": "it",
    "en": "en-us",
    "fr": "fr-fr",
    "ja": "ja",
    "zh": "cmn",
}


@lru_cache(maxsize=1)
def _backend_ready() -> bool:
    try:
        import espeakng_loader  # type: ignore[import-untyped]
        from phonemizer.backend.espeak.wrapper import EspeakWrapper  # type: ignore[import-untyped]

        EspeakWrapper.set_library(espeakng_loader.get_library_path())
        EspeakWrapper.set_data_path(espeakng_loader.get_data_path())
        return True
    except Exception as exc:  # noqa: BLE001 - IPA é opcional
        logger.debug("IPA indisponível: %s", exc)
        return False


def ipa(text: str, language: str | None) -> str | None:
    """Fonemas IPA do texto no idioma estudado (ou `None`)."""
    text = text.strip()
    if not text or not language or not _backend_ready():
        return None
    base = language.split("-", 1)[0].lower()
    espeak_language = _ESPEAK_LANGUAGES.get(base)
    if espeak_language is None:
        return None
    try:
        from phonemizer import phonemize  # type: ignore[import-untyped]

        result = phonemize(
            [text],
            language=espeak_language,
            backend="espeak",
            strip=True,
            with_stress=True,
        )
    except Exception as exc:  # noqa: BLE001 - dica, não requisito
        logger.debug("IPA falhou para %s: %s", language, exc)
        return None
    return result[0] if result else None
