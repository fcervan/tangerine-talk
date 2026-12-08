"""Conteúdo oficial de italiano e português (separado para caber no lint).

Os tipos vêm do `TypedDict` do seed; aqui os dados são literais simples.
"""

from __future__ import annotations

from typing import Any

# =============================================================================
# ITALIANO (it)
# =============================================================================

IT_ITEMS: list[dict[str, Any]] = [
    # A1 - Saudações
    {
        "key": "ciao",
        "kind": "word",
        "front_text": "Ciao",
        "example": "Ciao, Maria!",
        "glosses": {"pt-BR": "Olá/Tchau", "en-US": "Hello/Bye"},
    },
    {
        "key": "buongiorno_it",
        "kind": "phrase",
        "front_text": "Buongiorno",
        "example": "Buongiorno, professore.",
        "glosses": {"pt-BR": "Bom dia", "en-US": "Good morning"},
    },
    {
        "key": "buonasera_it",
        "kind": "phrase",
        "front_text": "Buonasera",
        "example": "Buonasera, signora.",
        "glosses": {"pt-BR": "Boa noite (ao chegar)", "en-US": "Good evening"},
    },
    {
        "key": "buonanotte_it",
        "kind": "word",
        "front_text": "Buonanotte",
        "example": "Buonanotte, mamma.",
        "glosses": {"pt-BR": "Boa noite (ao dormir)", "en-US": "Good night"},
    },
    {
        "key": "arrivederci",
        "kind": "word",
        "front_text": "Arrivederci",
        "example": "Arrivederci, amici!",
        "glosses": {"pt-BR": "Até logo", "en-US": "Goodbye"},
    },
    {
        "key": "grazie_it",
        "kind": "word",
        "front_text": "Grazie",
        "example": "Grazie per l'aiuto.",
        "glosses": {"pt-BR": "Obrigado", "en-US": "Thank you"},
    },
    {
        "key": "prego",
        "kind": "word",
        "front_text": "Prego",
        "example": "— Grazie! — Prego.",
        "glosses": {"pt-BR": "De nada", "en-US": "You're welcome"},
    },
    {
        "key": "come_stai_it",
        "kind": "phrase",
        "front_text": "Come stai?",
        "example": "Come stai? — Bene, grazie.",
        "glosses": {"pt-BR": "Como vai?", "en-US": "How are you?"},
    },
    {
        "key": "mi_chiamo_it",
        "kind": "phrase",
        "front_text": "Mi chiamo",
        "example": "Mi chiamo Luca.",
        "glosses": {"pt-BR": "Me chamo", "en-US": "My name is"},
    },
    # A1 - Números
    {
        "key": "uno_it",
        "kind": "word",
        "front_text": "Uno",
        "example": "Ho uno libro.",
        "glosses": {"pt-BR": "Um", "en-US": "One"},
    },
    {
        "key": "due_it",
        "kind": "word",
        "front_text": "Due",
        "example": "Due amici.",
        "glosses": {"pt-BR": "Dois", "en-US": "Two"},
    },
    {
        "key": "tre_it",
        "kind": "word",
        "front_text": "Tre",
        "example": "Tre mele.",
        "glosses": {"pt-BR": "Três", "en-US": "Three"},
    },
    {
        "key": "quattro_it",
        "kind": "word",
        "front_text": "Quattro",
        "example": "Quattro sedie.",
        "glosses": {"pt-BR": "Quatro", "en-US": "Four"},
    },
    {
        "key": "cinque_it",
        "kind": "word",
        "front_text": "Cinque",
        "example": "Cinque dita.",
        "glosses": {"pt-BR": "Cinco", "en-US": "Five"},
    },
    # A1 - Comida
    {
        "key": "acqua_it",
        "kind": "word",
        "front_text": "Acqua",
        "example": "Un bicchiere d'acqua.",
        "glosses": {"pt-BR": "Água", "en-US": "Water"},
    },
    {
        "key": "pane_it",
        "kind": "word",
        "front_text": "Pane",
        "example": "Pane fresco.",
        "glosses": {"pt-BR": "Pão", "en-US": "Bread"},
    },
    {
        "key": "mela_it",
        "kind": "word",
        "front_text": "Mela",
        "example": "Una mela rossa.",
        "glosses": {"pt-BR": "Maçã", "en-US": "Apple"},
    },
    # A2 - Família
    {
        "key": "madre_it",
        "kind": "word",
        "front_text": "Madre",
        "example": "Mia madre cucina.",
        "glosses": {"pt-BR": "Mãe", "en-US": "Mother"},
    },
    {
        "key": "padre_it",
        "kind": "word",
        "front_text": "Padre",
        "example": "Mio padre lavora.",
        "glosses": {"pt-BR": "Pai", "en-US": "Father"},
    },
    {
        "key": "fratello_it",
        "kind": "word",
        "front_text": "Fratello",
        "example": "Mio fratello studia.",
        "glosses": {"pt-BR": "Irmão", "en-US": "Brother"},
    },
]

IT_UNITS: list[dict[str, Any]] = [
    {
        "slug": "saluti",
        "title": "Saluti",
        "description": "Cumprimentos e despedidas.",
        "level": "A1",
        "order": 1,
        "prerequisite": None,
        "lessons": [
            {
                "slug": "ciao-arrivederci",
                "title": "Ciao / Arrivederci",
                "order": 1,
                "xp": 10,
                "items": ["ciao", "buongiorno_it", "buonasera_it", "buonanotte_it", "arrivederci"],
                "exercises": [
                    {
                        "type": "flashcard",
                        "item": "ciao",
                        "prompt": "Ciao",
                        "answer": "Olá/Tchau",
                        "options": None,
                        "order": 1,
                    },
                    {
                        "type": "flashcard",
                        "item": "buongiorno_it",
                        "prompt": "Buongiorno",
                        "answer": "Bom dia",
                        "options": None,
                        "order": 2,
                    },
                    {
                        "type": "multiple_choice",
                        "item": "arrivederci",
                        "prompt": "Como se despede em italiano?",
                        "answer": "Arrivederci",
                        "options": ["Arrivederci", "Grazie", "Prego"],
                        "order": 3,
                    },
                ],
            },
            {
                "slug": "cortesia",
                "title": "Cortesia",
                "order": 2,
                "xp": 10,
                "items": ["grazie_it", "prego", "come_stai_it", "mi_chiamo_it"],
                "exercises": [
                    {
                        "type": "flashcard",
                        "item": "grazie_it",
                        "prompt": "Grazie",
                        "answer": "Obrigado",
                        "options": None,
                        "order": 1,
                    },
                    {
                        "type": "multiple_choice",
                        "item": "prego",
                        "prompt": "Resposta para «grazie»?",
                        "answer": "Prego",
                        "options": ["Prego", "Ciao", "Buonanotte"],
                        "order": 2,
                    },
                ],
            },
        ],
    },
    {
        "slug": "numeri",
        "title": "Numeri 1-5",
        "description": "Contar de um a cinco.",
        "level": "A1",
        "order": 2,
        "prerequisite": "saluti",
        "lessons": [
            {
                "slug": "uno-cinque",
                "title": "Uno a cinque",
                "order": 1,
                "xp": 10,
                "items": ["uno_it", "due_it", "tre_it", "quattro_it", "cinque_it"],
                "exercises": [
                    {
                        "type": "flashcard",
                        "item": "uno_it",
                        "prompt": "Uno",
                        "answer": "Um",
                        "options": None,
                        "order": 1,
                    },
                    {
                        "type": "multiple_choice",
                        "item": "tre_it",
                        "prompt": "Quanto é «tre»?",
                        "answer": "Três",
                        "options": ["Três", "Dois", "Quatro"],
                        "order": 2,
                    },
                ],
            },
        ],
    },
    {
        "slug": "cibo",
        "title": "Cibo",
        "description": "Comida e bebida.",
        "level": "A1",
        "order": 3,
        "prerequisite": "numeri",
        "lessons": [
            {
                "slug": "a-tavola",
                "title": "A tavola",
                "order": 1,
                "xp": 10,
                "items": ["acqua_it", "pane_it", "mela_it"],
                "exercises": [
                    {
                        "type": "flashcard",
                        "item": "acqua_it",
                        "prompt": "Acqua",
                        "answer": "Água",
                        "options": None,
                        "order": 1,
                    },
                    {
                        "type": "translation",
                        "item": "pane_it",
                        "prompt": "Pão",
                        "answer": "Pane",
                        "options": None,
                        "order": 2,
                    },
                ],
            },
        ],
    },
    {
        "slug": "famiglia_it",
        "title": "Famiglia",
        "description": "Membros da família.",
        "level": "A2",
        "order": 4,
        "prerequisite": "cibo",
        "lessons": [
            {
                "slug": "genitori",
                "title": "Genitori e fratelli",
                "order": 1,
                "xp": 15,
                "items": ["madre_it", "padre_it", "fratello_it"],
                "exercises": [
                    {
                        "type": "flashcard",
                        "item": "madre_it",
                        "prompt": "Madre",
                        "answer": "Mãe",
                        "options": None,
                        "order": 1,
                    },
                    {
                        "type": "flashcard",
                        "item": "fratello_it",
                        "prompt": "Fratello",
                        "answer": "Irmão",
                        "options": None,
                        "order": 2,
                    },
                ],
            },
        ],
    },
]

IT_DECKS: list[dict[str, Any]] = [
    {
        "slug": "essenziale-a1",
        "title": "Italiano A1 — Essenziale",
        "description": "Saluti, numeri e cibo.",
        "level": "A1",
        "items": ["ciao", "grazie_it", "prego", "uno_it", "due_it", "acqua_it", "pane_it"],
    },
]

# =============================================================================
# PORTUGUÊS (pt) - interface em pt-BR: lição monolingual
# =============================================================================

PT_ITEMS: list[dict[str, Any]] = [
    # A1 - Saudações
    {
        "key": "ola_pt",
        "kind": "word",
        "front_text": "Olá",
        "example": "Olá, Maria!",
        "glosses": {"pt-BR": "Oi", "en-US": "Hello"},
    },
    {
        "key": "bom_dia_pt",
        "kind": "phrase",
        "front_text": "Bom dia",
        "example": "Bom dia, professor.",
        "glosses": {"pt-BR": "Bom dia", "en-US": "Good morning"},
    },
    {
        "key": "boa_tarde_pt",
        "kind": "phrase",
        "front_text": "Boa tarde",
        "example": "Boa tarde, dona Ana.",
        "glosses": {"pt-BR": "Boa tarde", "en-US": "Good afternoon"},
    },
    {
        "key": "boa_noite_pt",
        "kind": "phrase",
        "front_text": "Boa noite",
        "example": "Boa noite, mãe.",
        "glosses": {"pt-BR": "Boa noite", "en-US": "Good night"},
    },
    {
        "key": "tchau_pt",
        "kind": "word",
        "front_text": "Tchau",
        "example": "Tchau, amigos!",
        "glosses": {"pt-BR": "Até logo", "en-US": "Bye"},
    },
    {
        "key": "ate_logo_pt",
        "kind": "phrase",
        "front_text": "Até logo",
        "example": "Até logo, pessoal.",
        "glosses": {"pt-BR": "Até mais", "en-US": "See you later"},
    },
    {
        "key": "obrigado_pt",
        "kind": "word",
        "front_text": "Obrigado",
        "example": "Obrigado pela ajuda.",
        "glosses": {"pt-BR": "Agradecimento", "en-US": "Thank you"},
    },
    {
        "key": "de_nada_pt",
        "kind": "phrase",
        "front_text": "De nada",
        "example": "— Obrigado! — De nada.",
        "glosses": {"pt-BR": "Sem problema", "en-US": "You're welcome"},
    },
    {
        "key": "como_vai_pt",
        "kind": "phrase",
        "front_text": "Como vai?",
        "example": "Como vai? — Bem, obrigado.",
        "glosses": {"pt-BR": "Tudo bem?", "en-US": "How are you?"},
    },
    {
        "key": "meu_nome_pt",
        "kind": "phrase",
        "front_text": "Meu nome é",
        "example": "Meu nome é Ana.",
        "glosses": {"pt-BR": "Eu me chamo", "en-US": "My name is"},
    },
    # A1 - Números
    {
        "key": "um_pt",
        "kind": "word",
        "front_text": "Um",
        "example": "Um livro.",
        "glosses": {"pt-BR": "1", "en-US": "One"},
    },
    {
        "key": "dois_pt",
        "kind": "word",
        "front_text": "Dois",
        "example": "Dois amigos.",
        "glosses": {"pt-BR": "2", "en-US": "Two"},
    },
    {
        "key": "tres_pt",
        "kind": "word",
        "front_text": "Três",
        "example": "Três maçãs.",
        "glosses": {"pt-BR": "3", "en-US": "Three"},
    },
    {
        "key": "quatro_pt",
        "kind": "word",
        "front_text": "Quatro",
        "example": "Quatro cadeiras.",
        "glosses": {"pt-BR": "4", "en-US": "Four"},
    },
    {
        "key": "cinco_pt",
        "kind": "word",
        "front_text": "Cinco",
        "example": "Cinco dedos.",
        "glosses": {"pt-BR": "5", "en-US": "Five"},
    },
    # A1 - Comida
    {
        "key": "agua_pt",
        "kind": "word",
        "front_text": "Água",
        "example": "Um copo de água.",
        "glosses": {"pt-BR": "Bebida", "en-US": "Water"},
    },
    {
        "key": "pao_pt",
        "kind": "word",
        "front_text": "Pão",
        "example": "Pão quentinho.",
        "glosses": {"pt-BR": "Alimento", "en-US": "Bread"},
    },
    {
        "key": "maca_pt",
        "kind": "word",
        "front_text": "Maçã",
        "example": "Uma maçã vermelha.",
        "glosses": {"pt-BR": "Fruta", "en-US": "Apple"},
    },
    # A2 - Família
    {
        "key": "mae_pt",
        "kind": "word",
        "front_text": "Mãe",
        "example": "Minha mãe cozinha.",
        "glosses": {"pt-BR": "Mamãe", "en-US": "Mother"},
    },
    {
        "key": "pai_pt",
        "kind": "word",
        "front_text": "Pai",
        "example": "Meu pai trabalha.",
        "glosses": {"pt-BR": "Papai", "en-US": "Father"},
    },
    {
        "key": "irmao_pt",
        "kind": "word",
        "front_text": "Irmão",
        "example": "Meu irmão estuda.",
        "glosses": {"pt-BR": "Irmão", "en-US": "Brother"},
    },
]

PT_UNITS: list[dict[str, Any]] = [
    {
        "slug": "saudacoes_pt",
        "title": "Saudações",
        "description": "Cumprimentos e despedidas.",
        "level": "A1",
        "order": 1,
        "prerequisite": None,
        "lessons": [
            {
                "slug": "primeiras-palavras",
                "title": "Primeiras palavras",
                "order": 1,
                "xp": 10,
                "items": ["ola_pt", "bom_dia_pt", "boa_tarde_pt", "boa_noite_pt", "tchau_pt"],
                "exercises": [
                    {
                        "type": "flashcard",
                        "item": "ola_pt",
                        "prompt": "Olá",
                        "answer": "Oi",
                        "options": None,
                        "order": 1,
                    },
                    {
                        "type": "flashcard",
                        "item": "bom_dia_pt",
                        "prompt": "Bom dia",
                        "answer": "Bom dia",
                        "options": None,
                        "order": 2,
                    },
                    {
                        "type": "multiple_choice",
                        "item": "tchau_pt",
                        "prompt": "Como se despede?",
                        "answer": "Tchau",
                        "options": ["Tchau", "Obrigado", "De nada"],
                        "order": 3,
                    },
                ],
            },
            {
                "slug": "agradecer",
                "title": "Agradecer",
                "order": 2,
                "xp": 10,
                "items": ["obrigado_pt", "de_nada_pt", "como_vai_pt", "meu_nome_pt"],
                "exercises": [
                    {
                        "type": "flashcard",
                        "item": "obrigado_pt",
                        "prompt": "Obrigado",
                        "answer": "Agradecimento",
                        "options": None,
                        "order": 1,
                    },
                    {
                        "type": "multiple_choice",
                        "item": "de_nada_pt",
                        "prompt": "Resposta para «obrigado»?",
                        "answer": "De nada",
                        "options": ["De nada", "Tchau", "Boa noite"],
                        "order": 2,
                    },
                ],
            },
        ],
    },
    {
        "slug": "numeros_pt",
        "title": "Números 1-5",
        "description": "Contar de um a cinco.",
        "level": "A1",
        "order": 2,
        "prerequisite": "saudacoes_pt",
        "lessons": [
            {
                "slug": "um-cinco",
                "title": "Um a cinco",
                "order": 1,
                "xp": 10,
                "items": ["um_pt", "dois_pt", "tres_pt", "quatro_pt", "cinco_pt"],
                "exercises": [
                    {
                        "type": "flashcard",
                        "item": "um_pt",
                        "prompt": "Um",
                        "answer": "1",
                        "options": None,
                        "order": 1,
                    },
                    {
                        "type": "multiple_choice",
                        "item": "tres_pt",
                        "prompt": "Quanto é «três»?",
                        "answer": "3",
                        "options": ["3", "2", "4"],
                        "order": 2,
                    },
                ],
            },
        ],
    },
    {
        "slug": "comida_pt",
        "title": "Comida",
        "description": "Comida e bebida.",
        "level": "A1",
        "order": 3,
        "prerequisite": "numeros_pt",
        "lessons": [
            {
                "slug": "a-mesa",
                "title": "À mesa",
                "order": 1,
                "xp": 10,
                "items": ["agua_pt", "pao_pt", "maca_pt"],
                "exercises": [
                    {
                        "type": "flashcard",
                        "item": "agua_pt",
                        "prompt": "Água",
                        "answer": "Bebida",
                        "options": None,
                        "order": 1,
                    },
                    {
                        "type": "translation",
                        "item": "pao_pt",
                        "prompt": "Bread",
                        "answer": "Pão",
                        "options": None,
                        "order": 2,
                    },
                ],
            },
        ],
    },
    {
        "slug": "familia_pt",
        "title": "Família",
        "description": "Membros da família.",
        "level": "A2",
        "order": 4,
        "prerequisite": "comida_pt",
        "lessons": [
            {
                "slug": "pais-irmaos",
                "title": "Pais e irmãos",
                "order": 1,
                "xp": 15,
                "items": ["mae_pt", "pai_pt", "irmao_pt"],
                "exercises": [
                    {
                        "type": "flashcard",
                        "item": "mae_pt",
                        "prompt": "Mãe",
                        "answer": "Mamãe",
                        "options": None,
                        "order": 1,
                    },
                    {
                        "type": "flashcard",
                        "item": "irmao_pt",
                        "prompt": "Irmão",
                        "answer": "Irmão",
                        "options": None,
                        "order": 2,
                    },
                ],
            },
        ],
    },
]

PT_DECKS: list[dict[str, Any]] = [
    {
        "slug": "essencial-pt-a1",
        "title": "Português A1 — Essencial",
        "description": "Saudações, números e comida.",
        "level": "A1",
        "items": ["ola_pt", "obrigado_pt", "de_nada_pt", "um_pt", "dois_pt", "agua_pt", "pao_pt"],
    },
]
