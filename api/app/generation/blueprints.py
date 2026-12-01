"""Blueprints de nível: o briefing mínimo que o modelo recebe.

Cada nível tem um plano fixo de unidades e lições. O modelo não decide a
estrutura: ele preenche os exercícios de uma lição já definida. Isso mantém o
volume estável (20 lições e 240 exercícios por nível) e garante que as quatro
habilidades estejam sempre presentes.

O nível ``ZERO`` é o único com regras editoriais próprias: alfabeto e sons,
números (unidade, dezena, centena, milhar), palavras isoladas e frases simples.
De A1 a C2 os temas são sugestões de progressão, não uma camada de conteúdo.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..models.constants import EXERCISE_SKILLS, LEVELS

EXERCISES_PER_LESSON = 12
LESSONS_PER_UNIT = 4
UNITS_PER_LEVEL = 5


@dataclass(frozen=True)
class SkillMix:
    """Peso de cada habilidade em uma lição.

    O total da lição é fixo (``EXERCISES_PER_LESSON``); os pesos só definem a
    proporção. ``counts`` usa o método do maior resto, então a soma sempre bate
    e o resultado é determinístico.
    """

    speaking: int = 3
    listening: int = 3
    writing: int = 3
    testing: int = 3

    def as_dict(self) -> dict[str, int]:
        return {
            "speaking": self.speaking,
            "listening": self.listening,
            "writing": self.writing,
            "testing": self.testing,
        }

    def counts(self, total: int = EXERCISES_PER_LESSON) -> dict[str, int]:
        weights = self.as_dict()
        weight_sum = sum(weights.values())
        if weight_sum <= 0:
            raise ValueError("O mix de habilidades precisa de pelo menos um peso positivo.")

        raw = {skill: total * weight / weight_sum for skill, weight in weights.items()}
        counts = {skill: int(value) for skill, value in raw.items()}
        remainder = total - sum(counts.values())
        # Ordem estável: maior parte fracionária, depois a ordem canônica.
        order = sorted(
            EXERCISE_SKILLS,
            key=lambda skill: (-(raw[skill] - counts[skill]), EXERCISE_SKILLS.index(skill)),
        )
        for skill in order[:remainder]:
            counts[skill] += 1
        return counts


@dataclass(frozen=True)
class LessonBlueprint:
    slug: str
    title: str
    objective: str
    # O que o aluno deve conseguir fazer ao fim da lição (vai para o prompt).
    can_do: str


@dataclass(frozen=True)
class UnitBlueprint:
    slug: str
    title: str
    goal: str
    topics: tuple[str, str, str, str]

    @property
    def lessons(self) -> tuple[LessonBlueprint, ...]:
        lessons = []
        for index, topic in enumerate(self.topics, start=1):
            lessons.append(
                LessonBlueprint(
                    slug=f"{self.slug}-{index}",
                    title=f"{self.title} · {topic}",
                    objective=f"{self.goal} Tópico da lição: {topic}.",
                    can_do=f"Usar {topic.lower()} em situações reais do nível, "
                    f"compreendendo e produzindo o conteúdo da lição.",
                )
            )
        return tuple(lessons)


@dataclass(frozen=True)
class LevelBlueprint:
    level: str
    label: str
    summary: str
    guidance: str
    units: tuple[UnitBlueprint, ...]
    skill_mix: SkillMix = field(default_factory=SkillMix)
    exercises_per_lesson: int = EXERCISES_PER_LESSON

    @property
    def lessons(self) -> tuple[LessonBlueprint, ...]:
        return tuple(lesson for unit in self.units for lesson in unit.lessons)

    @property
    def total_lessons(self) -> int:
        return len(self.lessons)

    @property
    def total_exercises(self) -> int:
        return self.total_lessons * self.exercises_per_lesson

    def skill_counts(self) -> dict[str, int]:
        return self.skill_mix.counts(self.exercises_per_lesson)

    def to_prompt_context(self) -> dict[str, object]:
        """Resumo serializável usado pelo prompt do plano e pelos testes."""

        return {
            "level": self.level,
            "label": self.label,
            "summary": self.summary,
            "guidance": self.guidance,
            "units": [
                {"slug": unit.slug, "title": unit.title, "goal": unit.goal}
                for unit in self.units
            ],
            "lessons": [
                {"slug": lesson.slug, "title": lesson.title, "objective": lesson.objective}
                for lesson in self.lessons
            ],
            "exercises_per_lesson": self.exercises_per_lesson,
            "skill_counts": self.skill_counts(),
            "total_lessons": self.total_lessons,
            "total_exercises": self.total_exercises,
        }


UnitSpec = tuple[str, str, str, tuple[str, str, str, str]]


def _units(*items: UnitSpec) -> tuple[UnitBlueprint, ...]:
    return tuple(
        UnitBlueprint(slug=slug, title=title, goal=goal, topics=topics)
        for slug, title, goal, topics in items
    )


# ---------------------------------------------------------------------------
# ZERO — "Não sei nada!": alfabeto, sons, números, palavras e frases simples.
# ---------------------------------------------------------------------------

ZERO = LevelBlueprint(
    level="ZERO",
    label="Não sei nada!",
    summary=(
        "Ponto de partida para quem nunca estudou o idioma: alfabeto, sons, "
        "números, palavras isoladas e frases de sobrevivência."
    ),
    guidance=(
        "Nunca pressuponha conhecimento prévio. Ensine o alfabeto e os sons do "
        "idioma, números de 0 a 9999 (unidade, dezena, centena e milhar), "
        "palavras isoladas de alta frequência e frases curtas como 'Bom dia' e "
        "'Qual é o seu nome?'. Use frases de no máximo 6 palavras, sempre com "
        "tradução/glossa no idioma da interface e áudio em ritmo lento. Não "
        "introduza gramática abstrata: mostre padrões por repetição."
    ),
    units=_units(
        (
            "zero-alphabet",
            "Alfabeto e sons",
            "Reconhecer as letras e os sons básicos do idioma.",
            (
                "o alfabeto e o nome das letras",
                "sons que não existem no português",
                "vogais e consoantes mais frequentes",
                "ler palavras curtas em voz alta",
            ),
        ),
        (
            "zero-numbers",
            "Números",
            "Contar e reconhecer números do zero ao milhar.",
            (
                "unidades de 0 a 9",
                "dezenas de 10 a 99",
                "centenas de 100 a 999",
                "milhares e números do dia a dia",
            ),
        ),
        (
            "zero-first-words",
            "Primeiras palavras",
            "Nomear pessoas, objetos e lugares com palavras isoladas.",
            (
                "cumprimentos e despedidas",
                "família e pessoas",
                "comida e bebida",
                "lugares e objetos da casa",
            ),
        ),
        (
            "zero-simple-phrases",
            "Frases simples",
            "Dizer e entender frases curtas de sobrevivência.",
            (
                "Bom dia, boa tarde, boa noite",
                "Qual é o seu nome? / Meu nome é...",
                "Por favor, obrigado, desculpe",
                "Eu quero / Eu preciso / Onde está...?",
            ),
        ),
        (
            "zero-first-conversation",
            "Primeira conversa",
            "Sobreviver a uma conversa curta e previsível.",
            (
                "apresentar-se em três frases",
                "país, cidade e idioma",
                "números de telefone e idades",
                "pedir para repetir e falar devagar",
            ),
        ),
    ),
    skill_mix=SkillMix(speaking=3, listening=3, writing=3, testing=3),
)


# ---------------------------------------------------------------------------
# A1 — sobrevivência e rotina.
# ---------------------------------------------------------------------------

A1 = LevelBlueprint(
    level="A1",
    label="A1 · Iniciante",
    summary="Frases isoladas e situações previsíveis do dia a dia.",
    guidance=(
        "Trabalhe present simples, artigo, plural, pronomes pessoais, "
        "possessivos e perguntas básicas. Vocabulário concreto e cotidiano. "
        "Frases de até 10 palavras; uma estrutura gramatical por lição."
    ),
    units=_units(
        (
            "a1-greetings",
            "Apresentações",
            "Apresentar-se, cumprimentar e despedir-se.",
            (
                "nome, idade e nacionalidade",
                "saudações por horário",
                "profissões e estudos",
                "despedidas e cortesia",
            ),
        ),
        (
            "a1-daily",
            "Rotina",
            "Falar de horários, hábitos e atividades diárias.",
            (
                "horas e dias da semana",
                "verbos de rotina",
                "refeições e comida",
                "advérbios de frequência",
            ),
        ),
        (
            "a1-places",
            "Cidade e deslocamento",
            "Pedir informação e localizar lugares.",
            (
                "lugares da cidade",
                "direções básicas",
                "transporte e bilhetes",
                "compras simples",
            ),
        ),
        (
            "a1-people",
            "Pessoas e família",
            "Descrever pessoas e relações.",
            (
                "família e parentesco",
                "aparência física",
                "personalidade",
                "gostos e preferências",
            ),
        ),
        (
            "a1-past",
            "Fim de semana",
            "Contar o que fez em situações simples.",
            (
                "passado de verbos comuns",
                "atividades de lazer",
                "tempo livre",
                "convites e respostas",
            ),
        ),
    ),
)


# ---------------------------------------------------------------------------
# A2 — necessidades, passado e planos.
# ---------------------------------------------------------------------------

A2 = LevelBlueprint(
    level="A2",
    label="A2 · Básico",
    summary="Trocas simples, passado e planos com vocabulário ampliado.",
    guidance=(
        "Amplie para passado, futuro próximo, comparativos e conectores "
        "básicos. Textos curtos de 2 a 4 frases. Uma dificuldade por exercício."
    ),
    units=_units(
        (
            "a2-shopping",
            "Compras e serviços",
            "Resolver compras, trocas e serviços.",
            (
                "preços, tamanhos e cores",
                "no restaurante",
                "no hotel",
                "reclamações simples",
            ),
        ),
        (
            "a2-health",
            "Saúde e corpo",
            "Descrever sintomas e pedir ajuda.",
            (
                "partes do corpo",
                "sintomas e remédios",
                "na farmácia",
                "marcar consulta",
            ),
        ),
        (
            "a2-work",
            "Trabalho e estudo",
            "Falar de trabalho, estudo e obrigações.",
            (
                "rotina profissional",
                "ferramentas e tarefas",
                "pedir e dar permissão",
                "mensagens e e-mails curtos",
            ),
        ),
        (
            "a2-travel",
            "Viagem",
            "Organizar uma viagem e resolver imprevistos.",
            (
                "reservas e horários",
                "aeroporto e estação",
                "documentos e bagagem",
                "pedir informações na rua",
            ),
        ),
        (
            "a2-stories",
            "Contar histórias",
            "Narrar experiências passadas em sequência.",
            (
                "passado simples e contínuo",
                "marcadores de tempo",
                "emoções e reações",
                "contar um imprevisto",
            ),
        ),
    ),
)


# ---------------------------------------------------------------------------
# B1 — opinião, narrativa e situações menos previsíveis.
# ---------------------------------------------------------------------------

B1 = LevelBlueprint(
    level="B1",
    label="B1 · Intermediário",
    summary="Opinião, narrativa e conversas menos previsíveis.",
    guidance=(
        "Priorize produção com justificativa: opinião + razão, narração com "
        "conectores, hipóteses simples. Textos de 4 a 8 frases. Aceite mais de "
        "uma resposta correta na Fala, mas exija a estrutura-alvo na Escrita."
    ),
    units=_units(
        (
            "b1-opinion",
            "Opiniões",
            "Dar e sustentar opiniões simples.",
            (
                "concordar e discordar",
                "gostos e preferências",
                "comparar opções",
                "justificar com porque",
            ),
        ),
        (
            "b1-media",
            "Mídia e tecnologia",
            "Comentar notícias, séries e tecnologia.",
            (
                "resumir uma notícia",
                "falar de séries e filmes",
                "redes sociais e privacidade",
                "vantagens e desvantagens",
            ),
        ),
        (
            "b1-work-life",
            "Trabalho e carreira",
            "Falar de experiências e planos profissionais.",
            (
                "currículo e entrevista",
                "experiência e habilidades",
                "planos de carreira",
                "reuniões e prazos",
            ),
        ),
        (
            "b1-society",
            "Sociedade e ambiente",
            "Discutir temas coletivos do cotidiano.",
            (
                "cidade e mobilidade",
                "meio ambiente",
                "educação e saúde",
                "consumo e desperdício",
            ),
        ),
        (
            "b1-hypothetical",
            "Planos e hipóteses",
            "Falar de possibilidades e condições.",
            (
                "futuro e intenções",
                "condições com se",
                "conselhos e sugestões",
                "arrependimentos simples",
            ),
        ),
    ),
    skill_mix=SkillMix(speaking=3, listening=2, writing=4, testing=3),
)


# ---------------------------------------------------------------------------
# B2 — argumentação e textos mais longos.
# ---------------------------------------------------------------------------

B2 = LevelBlueprint(
    level="B2",
    label="B2 · Intermediário avançado",
    summary="Argumentação, nuances e textos mais longos.",
    guidance=(
        "Exija argumentos com evidência, coesão e registro adequado. Textos de "
        "8 a 12 frases. Contraste tempos verbais, conectores formais e "
        "vocabulário abstrato moderado."
    ),
    units=_units(
        (
            "b2-argument",
            "Argumentação",
            "Construir argumentos com evidência e refutação.",
            (
                "tese e evidência",
                "refutar com respeito",
                "conectores formais",
                "conclusão e síntese",
            ),
        ),
        (
            "b2-culture",
            "Cultura e identidade",
            "Discutir cultura, língua e identidade.",
            (
                "tradições e costumes",
                "música, arte e literatura",
                "regionalismos",
                "identidade e pertencimento",
            ),
        ),
        (
            "b2-science",
            "Ciência e saúde",
            "Explicar e questionar informação científica.",
            (
                "notícias científicas",
                "hábitos e bem-estar",
                "riscos e benefícios",
                "desinformação",
            ),
        ),
        (
            "b2-money",
            "Dinheiro e consumo",
            "Negociar, planejar e opinar sobre consumo.",
            (
                "orçamento pessoal",
                "negociação",
                "publicidade e consumo",
                "trabalho remoto e renda",
            ),
        ),
        (
            "b2-formal",
            "Situações formais",
            "Comunicar-se em contextos profissionais e formais.",
            (
                "e-mails formais",
                "apresentações curtas",
                "atendimento e reclamação",
                "entrevista de emprego",
            ),
        ),
    ),
    skill_mix=SkillMix(speaking=2, listening=3, writing=4, testing=3),
)


# ---------------------------------------------------------------------------
# C1 — fluência, estilo e discurso complexo.
# ---------------------------------------------------------------------------

C1 = LevelBlueprint(
    level="C1",
    label="C1 · Avançado",
    summary="Discurso complexo, estilo e precisão em contextos variados.",
    guidance=(
        "Trabalhe registro, ironia leve, implícitos e coesão de textos longos. "
        "Exija reformulação e paráfrase. Textos de 12 a 18 frases ou 2 a 3 "
        "parágrafos curtos."
    ),
    units=_units(
        (
            "c1-nuance",
            "Nuance",
            "Perceber e produzir nuances de significado.",
            (
                "sinônimos e conotação",
                "ironia e humor",
                "modalização e cautela",
                "paráfrase e reformulação",
            ),
        ),
        (
            "c1-debate",
            "Debate",
            "Debater temas abstratos com estrutura e evidência.",
            (
                "estruturar um debate",
                "dados e fontes",
                "concessão e contra-argumento",
                "mediação e consenso",
            ),
        ),
        (
            "c1-academic",
            "Texto acadêmico",
            "Ler e produzir texto expositivo/argumentativo.",
            (
                "resumo e abstract",
                "citação e referência",
                "coesão entre parágrafos",
                "registro acadêmico",
            ),
        ),
        (
            "c1-professional",
            "Comunicação profissional",
            "Atuar em reuniões, negociações e apresentações.",
            (
                "reuniões e atas",
                "negociação complexa",
                "apresentação com dados",
                "feedback difícil",
            ),
        ),
        (
            "c1-idioms",
            "Expressões e cultura",
            "Usar expressões idiomáticas com adequação.",
            (
                "expressões idiomáticas",
                "provérbios e ditados",
                "referências culturais",
                "humor e subtexto",
            ),
        ),
    ),
    skill_mix=SkillMix(speaking=3, listening=2, writing=4, testing=3),
)


# ---------------------------------------------------------------------------
# C2 — maestria, registro e ambigüidade.
# ---------------------------------------------------------------------------

C2 = LevelBlueprint(
    level="C2",
    label="C2 · Proficiente",
    summary="Maestria: registro fino, ambigüidade e produção quase nativa.",
    guidance=(
        "Explore estilos, gêneros e registros; ambiguidade, elipse e "
        "pressuposição. Peça produção longa e revisão crítica. Textos de 3 a 5 "
        "parágrafos ou trechos literários curtos."
    ),
    units=_units(
        (
            "c2-register",
            "Registro e estilo",
            "Adequar registro e estilo ao contexto.",
            (
                "formal, neutro e informal",
                "estilo literário",
                "jornalístico e ensaístico",
                "revisão e edição",
            ),
        ),
        (
            "c2-ambiguity",
            "Ambigüidade e implícito",
            "Interpretar pressupostos, elipse e ironia.",
            (
                "pressuposição",
                "elipse e referência",
                "ironia e sarcasmo",
                "mal-entendidos culturais",
            ),
        ),
        (
            "c2-literature",
            "Literatura e arte",
            "Analisar e comentar textos literários.",
            (
                "poesia e ritmo",
                "narrativa e ponto de vista",
                "crítica e resenha",
                "tradução criativa",
            ),
        ),
        (
            "c2-public",
            "Discurso público",
            "Produzir discurso persuasivo e especializado.",
            (
                "discurso persuasivo",
                "entrevista e imprensa",
                "painel e conferência",
                "resposta sob pressão",
            ),
        ),
        (
            "c2-specialized",
            "Linguagem especializada",
            "Transitar por jargões técnicos e institucionais.",
            (
                "jurídico e administrativo",
                "negócios e finanças",
                "ciência e tecnologia",
                "saúde e ética",
            ),
        ),
    ),
    skill_mix=SkillMix(speaking=2, listening=2, writing=5, testing=3),
)


BLUEPRINTS: dict[str, LevelBlueprint] = {
    blueprint.level: blueprint
    for blueprint in (ZERO, A1, A2, B1, B2, C1, C2)
}

if set(BLUEPRINTS) != set(LEVELS):  # pragma: no cover - proteção de sanidade
    raise RuntimeError("Blueprints e níveis divergiram.")


def get_blueprint(level: str) -> LevelBlueprint:
    """Devolve o blueprint do nível, com mensagem clara para nível inválido."""

    try:
        return BLUEPRINTS[level.strip().upper()]
    except KeyError as exc:
        raise ValueError(
            f"Nível inválido: {level!r}. Use um de {', '.join(LEVELS)}."
        ) from exc


@dataclass(frozen=True)
class ScriptProfile:
    """Como o idioma é escrito — usado para alfabeto, transliteração e TTS."""

    language: str
    script: str
    # Idiomas com escrita não latina precisam de romanização nas dicas.
    needs_transliteration: bool
    # Direção da escrita (para o player e para o outline).
    direction: str = "ltr"


_SCRIPT_BY_LANGUAGE = {
    "pt-BR": ScriptProfile("pt-BR", "latim", False),
    "en-US": ScriptProfile("en-US", "latim", False),
    "es-ES": ScriptProfile("es-ES", "latim", False),
    "fr-FR": ScriptProfile("fr-FR", "latim", False),
    "it-IT": ScriptProfile("it-IT", "latim", False),
    "ja-JP": ScriptProfile("ja-JP", "japonês (hiragana, katakana, kanji)", True),
    "zh-CN": ScriptProfile("zh-CN", "han (simplificado)", True),
}


def script_profile(language: str) -> ScriptProfile:
    """Perfil de escrita do idioma; desconhecido assume alfabeto latino."""

    return _SCRIPT_BY_LANGUAGE.get(language, ScriptProfile(language, "latim", False))


def all_blueprints() -> tuple[LevelBlueprint, ...]:
    return tuple(BLUEPRINTS[level] for level in LEVELS)
