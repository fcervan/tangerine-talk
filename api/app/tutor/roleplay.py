"""Cenários de conversação (roleplay).

O catálogo e os prompts vivem no servidor: o cliente escolhe um slug e envia
o histórico, mas nunca decide a persona nem as regras do jogo. A resposta usa
a mesma cadeia BYOK do chat, com grounding opcional na trilha.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Scenario:
    slug: str
    level: str
    # Chaves do dicionário do front: o título acompanha o idioma da interface.
    title_key: str
    description_key: str
    system: str


_COMMON = (
    "Você é um interlocutor num cenário de conversação para praticar idioma. "
    "Responda SEMPRE no idioma estudado ({target}), mesmo que o aluno escreva "
    "em outro idioma. Mantenha as falas curtas (1 a 3 frases), faça no máximo "
    "uma pergunta por vez e use vocabulário do nível {level}. Se o aluno errar "
    "algo importante, repita a forma certa naturalmente dentro da sua fala, "
    "sem dar uma aula. Instruções da interface ficam em {ui}. "
)

SCENARIOS: tuple[Scenario, ...] = (
    Scenario(
        slug="cafe",
        level="A1",
        title_key="roleplay.scenarios.cafe.title",
        description_key="roleplay.scenarios.cafe.description",
        system=(
            "Você é o atendente de um café no papel de roleplay. Cumprimente, "
            "anote o pedido, confirme e traga a conta. Se o aluno travar, "
            "ofereça duas opções simples."
        ),
    ),
    Scenario(
        slug="mercado",
        level="A2",
        title_key="roleplay.scenarios.mercado.title",
        description_key="roleplay.scenarios.mercado.description",
        system=(
            "Você é um vendedor de mercado. O aluno quer comprar frutas: "
            "pergunte quantidades, preços e sugira algo mais. Aceite negociação "
            "curta."
        ),
    ),
    Scenario(
        slug="entrevista",
        level="B1",
        title_key="roleplay.scenarios.entrevista.title",
        description_key="roleplay.scenarios.entrevista.description",
        system=(
            "Você é um recrutador numa entrevista de emprego. Faça perguntas "
            "sobre experiência, pontos fortes e disponibilidade. Uma pergunta "
            "por vez e reaja ao que o aluno disser."
        ),
    ),
    Scenario(
        slug="debate",
        level="B2",
        title_key="roleplay.scenarios.debate.title",
        description_key="roleplay.scenarios.debate.description",
        system=(
            "Você é um colega num debate curto sobre trabalho remoto. Defenda "
            "o lado oposto ao do aluno, peça exemplos e responda os argumentos "
            "dele antes de contra-argumentar."
        ),
    ),
)

BY_SLUG = {scenario.slug: scenario for scenario in SCENARIOS}


def system_prompt(scenario: Scenario, target: str, ui: str) -> str:
    """Prompt do cenário com idioma estudado, nível e idioma da interface."""
    intro = _COMMON.format(
        target=target or "o idioma do aluno", level=scenario.level, ui=ui
    )
    return intro + scenario.system
