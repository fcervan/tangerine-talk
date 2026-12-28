"""Prompts de geração: plano do programa, lição, outline e validação.

Três regras valem em todos os prompts:

1. a **frase avaliada** fica no idioma estudado;
2. **enunciado, glossa e feedback** ficam no idioma da interface;
3. quando há currículo do usuário, todo exercício precisa citar o trecho que
   o originou (`source_ref`) — nada de conteúdo solto.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from ..models.constants import SKILL_EXERCISE_TYPES
from .blueprints import LessonBlueprint, LevelBlueprint, ScriptProfile
from .schemas import LessonDraft

# Limite de caracteres de currículo enviado por chamada. O restante é resumido
# pelo outline, para não estourar a janela do modelo.
CURRICULUM_EXCERPT_LIMIT = 12_000


@dataclass(frozen=True)
class Prompt:
    system: str
    user: str

    def as_messages(self) -> list[dict[str, str]]:
        return [
            {"role": "system", "content": self.system},
            {"role": "user", "content": self.user},
        ]


_BASE_SYSTEM = """\
Você é o gerador de conteúdo do Tangerine Talk, um tutor de idiomas.
Sua saída é sempre JSON válido, sem comentários, sem markdown e sem texto
fora do JSON. Você nunca inventa fatos sobre o currículo do usuário.
"""

_SKILL_MAP = "\n".join(
    f"- {skill}: {', '.join(types)}" for skill, types in SKILL_EXERCISE_TYPES.items()
)

# Exemplo de cada tipo: o modelo erra em campos estruturados quando só recebe
# o nome do tipo. Com o exemplo, os `payload` saem no formato que o player
# espera.
_TYPE_EXAMPLES = """\
- `read_aloud`, `repeat_after`, `answer_spoken` (Fala):
  {"skill": "speaking", "type": "read_aloud", "prompt": "...",
   "answer": "Me llamo Ana", "audio_text": "Me llamo Ana",
   "payload": {"expected": "Me llamo Ana", "min_score": 60}}
- `listen_choose` (Escuta, com alternativas):
  {"skill": "listening", "type": "listen_choose", "prompt": "...",
   "answer": "Gracias", "options": ["Gracias", "Adiós", "Por favor"],
   "audio_text": "Gracias"}
- `listen_type` (Escuta, ditado sem alternativas):
  {"skill": "listening", "type": "listen_type", "prompt": "...",
   "answer": "Buenos días", "audio_text": "Buenos días",
   "payload": {"answer_normalized": "buenos dias"}}
- `dictation` (Escuta):
  {"skill": "listening", "type": "dictation", "prompt": "...",
   "answer": "Buenos días", "audio_text": "Buenos días",
   "payload": {"answer_normalized": "buenos dias"}}
- `sentence_tiles` e `order_words` (Escrita): os blocos são exatamente as
  palavras da resposta, na ordem correta (a interface embaralha para o aluno):
  {"skill": "writing", "type": "sentence_tiles", "prompt": "...",
   "answer": "Me llamo Ana", "payload": {"tiles": ["Me", "llamo", "Ana"]}}
- `translate_write` (Escrita): {"skill": "writing", "type": "translate_write",
   "prompt": "...", "answer": "Eu me chamo Ana"}
- `fill_blank` (Escrita): {"skill": "writing", "type": "fill_blank",
   "prompt": "...", "answer": "Ana"}
- `matching` (Testes): {"skill": "testing", "type": "matching", "prompt": "...",
   "answer": "Ana = Ana",
   "payload": {"pairs": [{"left": "Ana", "right": "Ana"},
                         {"left": "perro", "right": "cão"}]}}
- `multiple_choice` e `quiz` (Testes, com alternativas):
  {"skill": "testing", "type": "multiple_choice", "prompt": "...",
   "answer": "Hola", "options": ["Hola", "Adiós", "Gracias"]}
- `flashcard` (Testes, resposta livre): {"skill": "testing", "type": "flashcard",
   "prompt": "...", "answer": "perro"}
- `image_naming` (Testes): {"skill": "testing", "type": "image_naming",
   "prompt": "...", "answer": "dog",
   "image_prompt": "A simple flat illustration of a dog, single object centered,
   plain white background, no people, no text."}"""


def _level_block(blueprint: LevelBlueprint) -> str:
    counts = blueprint.skill_counts()
    lines = [
        f"Nível: {blueprint.level} ({blueprint.label})",
        f"Resumo: {blueprint.summary}",
        f"Orientação pedagógica: {blueprint.guidance}",
        "Distribuição obrigatória por lição:",
        f"- Fala: {counts['speaking']}",
        f"- Escuta: {counts['listening']}",
        f"- Escrita: {counts['writing']}",
        f"- Testes: {counts['testing']}",
    ]
    if blueprint.level == "ZERO":
        lines.append(
            "Regra extra do ZERO: nada de gramática abstrata; ensine alfabeto, "
            "sons, números de 0 a 9999, palavras isoladas e frases de até 6 "
            "palavras, sempre com áudio e glossa."
        )
    return "\n".join(lines)


def _curriculum_block(excerpt: str | None) -> str:
    if not excerpt:
        return (
            "Origem do programa: temas clássicos do idioma (sem currículo do "
            "usuário). Use progressão CEFR e vocabulário de alta frequência."
        )
    text = excerpt[:CURRICULUM_EXCERPT_LIMIT]
    return (
        "Origem do programa: CURRÍCULO FORNECIDO PELO USUÁRIO. Todo exercício "
        "precisa vir deste material e citar em `source_ref` a seção ou frase "
        "que o originou. Não acrescente temas que não estejam no material.\n"
        "----- INÍCIO DO CURRÍCULO -----\n"
        f"{text}\n"
        "----- FIM DO CURRÍCULO -----"
    )


def program_plan_prompt(
    blueprint: LevelBlueprint,
    *,
    target_language: str,
    ui_language: str,
    curriculum_excerpt: str | None = None,
) -> Prompt:
    """Plano macro: unidades e lições do programa."""

    mode = "curriculum" if curriculum_excerpt else "standard"
    user = f"""\
Monte o plano de um programa de {target_language} para uma interface em \
{ui_language}, no nível {blueprint.level}.

{_level_block(blueprint)}

{_curriculum_block(curriculum_excerpt)}

O plano deve ter exatamente {len(blueprint.units)} unidades e \
{blueprint.total_lessons} lições no total. Se houver currículo, as unidades \
seguem a ordem do material.

Responda neste formato:
{{
  "target_language": "{target_language}",
  "level": "{blueprint.level}",
  "mode": "{mode}",
  "summary": "uma frase descrevendo o programa",
  "units": [
    {{"slug": "slug-curto", "title": "título no idioma da interface",
      "goal": "objetivo da unidade",
      "source_ref": "seção do currículo ou null"}}
  ]
}}
"""
    return Prompt(system=_BASE_SYSTEM, user=user)


def lesson_generation_prompt(
    blueprint: LevelBlueprint,
    lesson: LessonBlueprint,
    *,
    target_language: str,
    ui_language: str,
    script: ScriptProfile,
    curriculum_excerpt: str | None = None,
    vocabulary: Iterable[str] = (),
) -> Prompt:
    """Gera uma lição inteira, com os 12 exercícios já distribuídos."""

    counts = blueprint.skill_counts()
    vocabulary_block = (
        ", ".join(sorted(set(vocabulary))) if vocabulary else "(nenhum ainda)"
    )
    transliteration = (
        "Inclua romanização em `payload.transliteration` para toda palavra ou "
        "frase no idioma estudado."
        if script.needs_transliteration
        else "Não é necessário transliterar: o idioma usa escrita latina."
    )

    user = f"""\
Gere a lição "{lesson.title}" do programa de {target_language} (interface em \
{ui_language}).

Objetivo da lição: {lesson.objective}
Ao final, o aluno deve: {lesson.can_do}

{_level_block(blueprint)}

Escrita do idioma estudado: {script.script}. {transliteration}
Vocabulário já visto no programa: {vocabulary_block}

{_curriculum_block(curriculum_excerpt)}

Regras dos exercícios:
- `prompt` e `explanation` no idioma da interface ({ui_language}).
- `answer`, `options` e `audio_text` no idioma estudado ({target_language}).
- Nunca deixe `prompt` ou `answer` vazios.
- Não repita o mesmo item ou a mesma frase entre lições do programa: cada \
lição traz vocabulário novo (lições de revisão podem retomar o que já apareceu).
- Cada exercício precisa de um enunciado diferente dos outros da lição.
- A lição tem exatamente {blueprint.exercises_per_lesson} exercícios, \
distribuídos assim: Fala {counts['speaking']}, Escuta {counts['listening']}, \
Escrita {counts['writing']}, Testes {counts['testing']}.
- `type` precisa pertencer à habilidade em `skill`:
{_SKILL_MAP}
- Exercícios de Escuta e Fala exigem `audio_text` com a frase falada.
- `multiple_choice`, `listen_choose` e `quiz` exigem `options` com 3 ou 4 \
alternativas, incluindo a correta, e não podem repetir a resposta entre si.
- `sentence_tiles` e `order_words` exigem `payload.tiles` (lista de blocos, \
na ordem correta); o aluno recebe os blocos embaralhados.
- `matching` exige `payload.pairs` (lista de {{"left","right"}}).
- `dictation` e `listen_type` exigem `payload.answer_normalized` sem \
pontuação, para comparação tolerante.
- `read_aloud`, `repeat_after` e `answer_spoken` exigem `payload.expected` \
com a transcrição tolerada e `payload.min_score` entre 0 e 100.
- `image_naming` exige `image_prompt` em inglês, descrevendo uma cena simples \
sem texto na imagem.

Exemplos prontos (siga o formato, um exercício por item):
{_TYPE_EXAMPLES}

Responda neste formato:
{{
  "lesson": {{
    "slug": "{lesson.slug}",
    "title": "{lesson.title}",
    "objective": "{lesson.objective}",
    "items": [
      {{"front_text": "palavra no idioma estudado", "gloss": "tradução na interface",
        "example": "exemplo no idioma estudado"}}
    ],
    "exercises": [
      {{"skill": "speaking", "type": "read_aloud",
        "prompt": "enunciado no idioma da interface",
        "answer": "frase no idioma estudado",
        "payload": {{"expected": "frase", "min_score": 60}},
        "audio_text": "frase no idioma estudado",
        "explanation": "dica curta no idioma da interface"}}
    ]
  }}
}}
"""
    return Prompt(system=_BASE_SYSTEM, user=user)


def curriculum_outline_prompt(
    *,
    target_language: str,
    ui_language: str,
    level: str,
    extracted_text: str,
    source_type: str,
) -> Prompt:
    """Extrai um outline editável do material trazido pelo usuário."""

    text = extracted_text[:CURRICULUM_EXCERPT_LIMIT]
    user = f"""\
Leia o material abaixo ({source_type}) e proponha um outline de curso de \
{target_language} no nível {level}, com interface em {ui_language}.

Não invente conteúdo que não esteja no material. Se o material não for um \
currículo de idiomas, diga isso em `warnings` e proponha o máximo de \
aproveitamento honesto.

Formato:
{{
  "title": "título do material",
  "language": "{target_language} ou null se não for possível detectar",
  "summary": "resumo em uma ou duas frases",
  "themes": ["tema 1", "tema 2"],
  "units": [
    {{"slug": "slug-curto", "title": "unidade",
      "goal": "objetivo", "source_ref": "trecho/página/seção"}}
  ],
  "warnings": ["avisos para o usuário"]
}}

----- INÍCIO DO MATERIAL -----
{text}
----- FIM DO MATERIAL -----
"""
    return Prompt(system=_BASE_SYSTEM, user=user)


def validation_prompt(
    draft: LessonDraft,
    blueprint: LevelBlueprint,
    *,
    target_language: str,
    ui_language: str,
) -> Prompt:
    """LLM-as-judge: revisa o que o validador determinístico não alcança."""

    counts = blueprint.skill_counts()
    content = draft.model_dump_json(indent=2)
    user = f"""\
Revise esta lição de {target_language} (interface em {ui_language}) no nível \
{blueprint.level}. A distribuição esperada é Fala {counts['speaking']}, \
Escuta {counts['listening']}, Escrita {counts['writing']}, Testes \
{counts['testing']}.

Avalie, de 0 a 100, cada critério:
- `language`: o texto avaliado está no idioma estudado e o enunciado no idioma \
da interface?
- `accuracy`: respostas, alternativas e traduções estão corretas?
- `level`: o conteúdo cabe no nível {blueprint.level}?
- `skill_fit`: o exercício realmente treina a habilidade declarada?
- `variety`: há repetição excessiva de estrutura ou vocabulário?

Seja rigoroso: abaixo de 70 reprova. Responda apenas JSON:
{{"scores": {{"language": 0, "accuracy": 0, "level": 0, "skill_fit": 0, \
"variety": 0}}, "overall": 0, "approved": false, "issues": ["..."],
 "fixes": ["..."]}}

----- LIÇÃO -----
{content}
"""
    return Prompt(system=_BASE_SYSTEM, user=user)
