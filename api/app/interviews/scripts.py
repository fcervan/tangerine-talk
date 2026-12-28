"""Roteiros guiados dos primeiros estágios da entrevista (0 e 1).

Nestes estágios a fala do entrevistador é fixa — nada é gerado por LLM — para
que a conversa caiba no vocabulário que o aluno já aprendeu. A língua da
interface traduz as falas como dica. `accept` lista respostas equivalentes
(comparadas com a mesma regra determinística dos exercícios); `accept_any`
aceita qualquer resposta com conteúdo (perguntas pessoais).
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class ScriptStep:
    say: str
    translation: dict[str, str]
    accept: tuple[str, ...] = ()
    accept_any: bool = False


@dataclass(frozen=True, slots=True)
class Script:
    key: str
    stage: int
    steps: tuple[ScriptStep, ...]
    repair: str
    repair_translation: dict[str, str]
    closing: str
    closing_translation: dict[str, str]
    # As expressões que o aluno deveria produzir neste roteiro.
    target_phrases: tuple[str, ...] = field(default_factory=tuple)


def _step(
    say: str,
    accept: tuple[str, ...],
    pt: str,
    en: str,
    *,
    accept_any: bool = False,
) -> ScriptStep:
    return ScriptStep(
        say=say,
        translation={"pt-BR": pt, "en-US": en},
        accept=accept,
        accept_any=accept_any,
    )


_REPAIR: dict[str, dict[str, str]] = {
    "en": {
        "text": "Sorry, could you repeat that?",
        "pt-BR": "Desculpe, pode repetir?",
        "en-US": "Sorry, could you repeat that?",
    },
    "es": {
        "text": "Lo siento, ¿puedes repetir?",
        "pt-BR": "Desculpe, pode repetir?",
        "en-US": "Sorry, can you repeat?",
    },
    "pt": {
        "text": "Desculpe, pode repetir?",
        "pt-BR": "Desculpe, pode repetir?",
        "en-US": "Sorry, could you repeat that?",
    },
    "fr": {
        "text": "Désolé, tu peux répéter ?",
        "pt-BR": "Desculpe, pode repetir?",
        "en-US": "Sorry, can you repeat?",
    },
    "it": {
        "text": "Scusa, puoi ripetere?",
        "pt-BR": "Desculpe, pode repetir?",
        "en-US": "Sorry, can you repeat?",
    },
    "ja": {
        "text": "すみません、もう一度お願いします。",
        "pt-BR": "Desculpe, pode repetir?",
        "en-US": "Sorry, could you repeat that?",
    },
    "zh": {
        "text": "对不起，请再说一遍。",
        "pt-BR": "Desculpe, pode repetir?",
        "en-US": "Sorry, could you say that again?",
    },
}


def _t(lang: str) -> dict[str, str]:
    repair = _REPAIR[lang]
    return {"pt-BR": repair["pt-BR"], "en-US": repair["en-US"]}


# ── Estágio 0: primeiras palavras ─────────────────────────────────────────
_FIRST_WORDS: dict[str, Script] = {
    "pt": Script(
        key="first_words",
        stage=0,
        steps=(
            _step(
                "Bom dia! Seja bem-vindo.",
                ("bom dia", "oi", "olá", "ola", "boa tarde", "boa noite"),
                "Bom dia! Seja bem-vindo.",
                "Good morning! Welcome.",
            ),
            _step(
                "Como você está?",
                (
                    "estou bem",
                    "bem",
                    "tudo bem",
                    "estou bem obrigado",
                    "estou bem obrigada",
                    "bem obrigado",
                    "bem obrigada",
                    "ótimo",
                    "otimo",
                    "mais ou menos",
                ),
                "Como você está?",
                "How are you?",
            ),
            _step(
                "Qual é o seu nome?",
                (),
                "Qual é o seu nome?",
                "What is your name?",
                accept_any=True,
            ),
            _step(
                "Obrigado! Tchau, até mais!",
                ("tchau", "até mais", "ate mais", "até logo", "ate logo", "adeus"),
                "Obrigado! Tchau, até mais!",
                "Thank you! Bye, see you soon!",
            ),
        ),
        repair=_REPAIR["pt"]["text"],
        repair_translation={
            "pt-BR": "Desculpe, pode repetir?",
            "en-US": "Sorry, could you repeat that?",
        },
        closing="Foi ótimo conversar com você!",
        closing_translation={
            "pt-BR": "Foi ótimo conversar com você!",
            "en-US": "It was great talking to you!",
        },
        target_phrases=(
            "Bom dia!",
            "Como você está?",
            "Estou bem.",
            "Obrigado!",
            "Tchau, até mais!",
        ),
    ),
    "en": Script(
        key="first_words",
        stage=0,
        steps=(
            _step(
                "Good morning! Welcome.",
                ("good morning", "hello", "hi", "morning", "good afternoon", "good evening"),
                "Bom dia! Seja bem-vindo.",
                "Good morning! Welcome.",
            ),
            _step(
                "How are you today?",
                (
                    "i'm fine",
                    "i am fine",
                    "fine",
                    "good",
                    "great",
                    "very well",
                    "i'm good",
                    "i am good",
                    "ok",
                    "okay",
                    "not bad",
                    "so so",
                    "i'm ok",
                    "i am ok",
                    "happy",
                    "tired",
                ),
                "Como você está hoje?",
                "How are you today?",
            ),
            _step(
                "What is your name?",
                (),
                "Qual é o seu nome?",
                "What is your name?",
                accept_any=True,
            ),
            _step(
                "Thank you! Goodbye, see you soon.",
                ("goodbye", "bye", "bye bye", "see you", "see you soon", "see you later"),
                "Obrigado! Tchau, até logo.",
                "Thank you! Goodbye, see you soon.",
            ),
        ),
        repair=_REPAIR["en"]["text"],
        repair_translation=_t("en"),
        closing="It was great to meet you!",
        closing_translation={
            "pt-BR": "Foi ótimo conhecer você!",
            "en-US": "It was great to meet you!",
        },
        target_phrases=(
            "Good morning!",
            "How are you?",
            "I'm fine, thank you.",
            "Goodbye!",
            "See you soon!",
        ),
    ),
    "es": Script(
        key="first_words",
        stage=0,
        steps=(
            _step(
                "¡Buenos días! Bienvenido.",
                ("buenos días", "buenos dias", "hola", "buenas", "buenas tardes", "buenas noches"),
                "Bom dia! Seja bem-vindo.",
                "Good morning! Welcome.",
            ),
            _step(
                "¿Cómo estás?",
                (
                    "estoy bien",
                    "bien",
                    "muy bien",
                    "bien gracias",
                    "estoy bien gracias",
                    "más o menos",
                    "mas o menos",
                    "genial",
                    "estoy mal",
                ),
                "Como você está?",
                "How are you?",
            ),
            _step(
                "¿Cómo te llamas?", (), "Qual é o seu nome?", "What is your name?", accept_any=True
            ),
            _step(
                "¡Gracias! ¡Adiós, hasta pronto!",
                ("adiós", "adios", "chao", "hasta luego", "hasta pronto", "hasta la vista"),
                "Obrigado! Tchau, até logo!",
                "Thank you! Goodbye, see you soon!",
            ),
        ),
        repair=_REPAIR["es"]["text"],
        repair_translation=_t("es"),
        closing="¡Fue un placer hablar contigo!",
        closing_translation={
            "pt-BR": "Foi um prazer falar com você!",
            "en-US": "It was a pleasure talking to you!",
        },
        target_phrases=(
            "¡Buenos días!",
            "¿Cómo estás?",
            "Estoy bien, gracias.",
            "¡Gracias!",
            "¡Adiós, hasta pronto!",
        ),
    ),
    "fr": Script(
        key="first_words",
        stage=0,
        steps=(
            _step(
                "Bonjour ! Bienvenue.",
                ("bonjour", "salut", "bonsoir"),
                "Bom dia! Seja bem-vindo.",
                "Hello! Welcome.",
            ),
            _step(
                "Comment ça va ?",
                (
                    "ça va",
                    "ca va",
                    "je vais bien",
                    "bien",
                    "très bien",
                    "tres bien",
                    "ça va bien",
                    "comme ci comme ça",
                ),
                "Como você está?",
                "How are you?",
            ),
            _step(
                "Comment tu t'appelles ?",
                (),
                "Qual é o seu nome?",
                "What is your name?",
                accept_any=True,
            ),
            _step(
                "Merci ! Au revoir, à bientôt !",
                ("au revoir", "salut", "à bientôt", "a bientot", "à plus", "a plus", "bye"),
                "Obrigado! Tchau, até logo!",
                "Thank you! Goodbye, see you soon!",
            ),
        ),
        repair=_REPAIR["fr"]["text"],
        repair_translation=_t("fr"),
        closing="C'était un plaisir de te parler !",
        closing_translation={
            "pt-BR": "Foi um prazer falar com você!",
            "en-US": "It was a pleasure talking to you!",
        },
        target_phrases=(
            "Bonjour !",
            "Comment ça va ?",
            "Je vais bien, merci.",
            "Merci !",
            "Au revoir, à bientôt !",
        ),
    ),
    "it": Script(
        key="first_words",
        stage=0,
        steps=(
            _step(
                "Buongiorno! Benvenuto.",
                ("buongiorno", "ciao", "buonasera", "salve"),
                "Bom dia! Seja bem-vindo.",
                "Good morning! Welcome.",
            ),
            _step(
                "Come stai?",
                (
                    "sto bene",
                    "bene",
                    "benissimo",
                    "molto bene",
                    "così così",
                    "abbastanza bene",
                    "male",
                ),
                "Como você está?",
                "How are you?",
            ),
            _step(
                "Come ti chiami?", (), "Qual é o seu nome?", "What is your name?", accept_any=True
            ),
            _step(
                "Grazie! Arrivederci, a presto!",
                ("arrivederci", "ciao", "a presto", "a dopo", "addio"),
                "Obrigado! Tchau, até logo!",
                "Thank you! Goodbye, see you soon!",
            ),
        ),
        repair=_REPAIR["it"]["text"],
        repair_translation=_t("it"),
        closing="È stato un piacere parlare con te!",
        closing_translation={
            "pt-BR": "Foi um prazer falar com você!",
            "en-US": "It was a pleasure talking to you!",
        },
        target_phrases=(
            "Buongiorno!",
            "Come stai?",
            "Sto bene, grazie.",
            "Grazie!",
            "Arrivederci, a presto!",
        ),
    ),
    "ja": Script(
        key="first_words",
        stage=0,
        steps=(
            _step(
                "おはようございます！ようこそ。",
                ("おはようございます", "おはよう", "こんにちは", "こんばんは"),
                "Bom dia! Seja bem-vindo.",
                "Good morning! Welcome.",
            ),
            _step(
                "お元気ですか？",
                ("元気です", "はい、元気です", "げんきです", "まあまあです", "元気"),
                "Como você está?",
                "How are you?",
            ),
            _step(
                "お名前は何ですか？",
                (),
                "Qual é o seu nome?",
                "What is your name?",
                accept_any=True,
            ),
            _step(
                "ありがとうございました！さようなら、またね！",
                ("さようなら", "さよなら", "またね", "じゃあね", "バイバイ"),
                "Obrigado! Tchau, até logo!",
                "Thank you! Goodbye, see you soon!",
            ),
        ),
        repair=_REPAIR["ja"]["text"],
        repair_translation=_t("ja"),
        closing="お会いできて嬉しかったです！",
        closing_translation={
            "pt-BR": "Foi ótimo conhecer você!",
            "en-US": "It was great to meet you!",
        },
        target_phrases=(
            "おはようございます！",
            "お元気ですか？",
            "元気です。",
            "ありがとうございます！",
            "さようなら、またね！",
        ),
    ),
    "zh": Script(
        key="first_words",
        stage=0,
        steps=(
            _step(
                "早上好！欢迎。",
                ("早上好", "你好", "您好", "上午好", "下午好", "晚上好"),
                "Bom dia! Seja bem-vindo.",
                "Good morning! Welcome.",
            ),
            _step(
                "你好吗？",
                ("我很好", "很好", "好", "还不错", "还好", "我很好，谢谢", "不错"),
                "Como você está?",
                "How are you?",
            ),
            _step(
                "你叫什么名字？", (), "Qual é o seu nome?", "What is your name?", accept_any=True
            ),
            _step(
                "谢谢！再见，回头见！",
                ("再见", "拜拜", "回头见", "再会"),
                "Obrigado! Tchau, até logo!",
                "Thank you! Goodbye, see you soon!",
            ),
        ),
        repair=_REPAIR["zh"]["text"],
        repair_translation=_t("zh"),
        closing="很高兴认识你！",
        closing_translation={
            "pt-BR": "Foi ótimo conhecer você!",
            "en-US": "It was great to meet you!",
        },
        target_phrases=("早上好！", "你好吗？", "我很好。", "谢谢！", "再见，回头见！"),
    ),
}

# ── Estágio 1: apresentação pessoal ────────────────────────────────────────
_INTRO: dict[str, Script] = {
    "pt": Script(
        key="introduction",
        stage=1,
        steps=(
            _step(
                "Olá! Vamos praticar uma entrevista curta. Como você está hoje?",
                (),
                "Olá! Vamos praticar uma entrevista curta. Como você está hoje?",
                "Hello! Let's practice a short interview. How are you today?",
                accept_any=True,
            ),
            _step(
                "Qual é o seu nome?",
                (),
                "Qual é o seu nome?",
                "What is your name?",
                accept_any=True,
            ),
            _step("De onde você é?", (), "De onde você é?", "Where are you from?", accept_any=True),
            _step(
                "O que você gosta de fazer no tempo livre?",
                (),
                "O que você gosta de fazer no tempo livre?",
                "What do you like to do in your free time?",
                accept_any=True,
            ),
            _step(
                "Por que você está aprendendo este idioma?",
                (),
                "Por que você está aprendendo este idioma?",
                "Why are you learning this language?",
                accept_any=True,
            ),
        ),
        repair=_REPAIR["pt"]["text"],
        repair_translation=_t("pt"),
        closing="Obrigado pelas respostas! Até a próxima.",
        closing_translation={
            "pt-BR": "Obrigado pelas respostas! Até a próxima.",
            "en-US": "Thank you for your answers! See you next time.",
        },
        target_phrases=(
            "Olá! Como você está?",
            "Meu nome é…",
            "Eu sou de…",
            "Eu gosto de…",
            "Eu aprendo porque…",
        ),
    ),
    "en": Script(
        key="introduction",
        stage=1,
        steps=(
            _step(
                "Hello! Let's practice a short interview. How are you today?",
                (),
                "Olá! Vamos praticar uma entrevista curta. Como você está hoje?",
                "Hello! Let's practice a short interview. How are you today?",
                accept_any=True,
            ),
            _step(
                "What is your name?",
                (),
                "Qual é o seu nome?",
                "What is your name?",
                accept_any=True,
            ),
            _step(
                "Where are you from?", (), "De onde você é?", "Where are you from?", accept_any=True
            ),
            _step(
                "What do you like to do in your free time?",
                (),
                "O que você gosta de fazer no tempo livre?",
                "What do you like to do in your free time?",
                accept_any=True,
            ),
            _step(
                "Why are you learning English?",
                (),
                "Por que você está aprendendo inglês?",
                "Why are you learning English?",
                accept_any=True,
            ),
        ),
        repair=_REPAIR["en"]["text"],
        repair_translation=_t("en"),
        closing="Thank you for your answers! See you next time.",
        closing_translation={
            "pt-BR": "Obrigado pelas respostas! Até a próxima.",
            "en-US": "Thank you for your answers! See you next time.",
        },
        target_phrases=(
            "Hello! How are you?",
            "My name is…",
            "I am from…",
            "I like to…",
            "I am learning because…",
        ),
    ),
    "es": Script(
        key="introduction",
        stage=1,
        steps=(
            _step(
                "¡Hola! Vamos a practicar una entrevista corta. ¿Cómo estás hoy?",
                (),
                "Olá! Vamos praticar uma entrevista curta. Como você está hoje?",
                "Hello! Let's practice a short interview. How are you today?",
                accept_any=True,
            ),
            _step(
                "¿Cómo te llamas?", (), "Qual é o seu nome?", "What is your name?", accept_any=True
            ),
            _step("¿De dónde eres?", (), "De onde você é?", "Where are you from?", accept_any=True),
            _step(
                "¿Qué te gusta hacer en tu tiempo libre?",
                (),
                "O que você gosta de fazer no tempo livre?",
                "What do you like to do in your free time?",
                accept_any=True,
            ),
            _step(
                "¿Por qué estás aprendiendo español?",
                (),
                "Por que você está aprendendo espanhol?",
                "Why are you learning Spanish?",
                accept_any=True,
            ),
        ),
        repair=_REPAIR["es"]["text"],
        repair_translation=_t("es"),
        closing="¡Gracias por tus respuestas! Hasta la próxima.",
        closing_translation={
            "pt-BR": "Obrigado pelas respostas! Até a próxima.",
            "en-US": "Thank you for your answers! See you next time.",
        },
        target_phrases=(
            "¡Hola! ¿Cómo estás?",
            "Me llamo…",
            "Soy de…",
            "Me gusta…",
            "Aprendo porque…",
        ),
    ),
    "fr": Script(
        key="introduction",
        stage=1,
        steps=(
            _step(
                "Salut ! On va pratiquer un petit entretien. Comment ça va aujourd'hui ?",
                (),
                "Olá! Vamos praticar uma entrevista curta. Como você está hoje?",
                "Hello! Let's practice a short interview. How are you today?",
                accept_any=True,
            ),
            _step(
                "Comment tu t'appelles ?",
                (),
                "Qual é o seu nome?",
                "What is your name?",
                accept_any=True,
            ),
            _step("Tu viens d'où ?", (), "De onde você é?", "Where are you from?", accept_any=True),
            _step(
                "Qu'est-ce que tu aimes faire pendant ton temps libre ?",
                (),
                "O que você gosta de fazer no tempo livre?",
                "What do you like to do in your free time?",
                accept_any=True,
            ),
            _step(
                "Pourquoi est-ce que tu apprends le français ?",
                (),
                "Por que você está aprendendo francês?",
                "Why are you learning French?",
                accept_any=True,
            ),
        ),
        repair=_REPAIR["fr"]["text"],
        repair_translation=_t("fr"),
        closing="Merci pour tes réponses ! À la prochaine.",
        closing_translation={
            "pt-BR": "Obrigado pelas respostas! Até a próxima.",
            "en-US": "Thank you for your answers! See you next time.",
        },
        target_phrases=(
            "Salut ! Comment ça va ?",
            "Je m'appelle…",
            "Je viens de…",
            "J'aime…",
            "J'apprends parce que…",
        ),
    ),
    "it": Script(
        key="introduction",
        stage=1,
        steps=(
            _step(
                "Ciao! Facciamo un breve colloquio. Come stai oggi?",
                (),
                "Olá! Vamos praticar uma entrevista curta. Como você está hoje?",
                "Hello! Let's practice a short interview. How are you today?",
                accept_any=True,
            ),
            _step(
                "Come ti chiami?", (), "Qual é o seu nome?", "What is your name?", accept_any=True
            ),
            _step("Di dove sei?", (), "De onde você é?", "Where are you from?", accept_any=True),
            _step(
                "Cosa ti piace fare nel tempo libero?",
                (),
                "O que você gosta de fazer no tempo livre?",
                "What do you like to do in your free time?",
                accept_any=True,
            ),
            _step(
                "Perché stai imparando l'italiano?",
                (),
                "Por que você está aprendendo italiano?",
                "Why are you learning Italian?",
                accept_any=True,
            ),
        ),
        repair=_REPAIR["it"]["text"],
        repair_translation=_t("it"),
        closing="Grazie per le tue risposte! Alla prossima.",
        closing_translation={
            "pt-BR": "Obrigado pelas respostas! Até a próxima.",
            "en-US": "Thank you for your answers! See you next time.",
        },
        target_phrases=(
            "Ciao! Come stai?",
            "Mi chiamo…",
            "Sono di…",
            "Mi piace…",
            "Imparo perché…",
        ),
    ),
    "ja": Script(
        key="introduction",
        stage=1,
        steps=(
            _step(
                "こんにちは！短い面接を練習しましょう。今日はお元気ですか？",
                (),
                "Olá! Vamos praticar uma entrevista curta. Como você está hoje?",
                "Hello! Let's practice a short interview. How are you today?",
                accept_any=True,
            ),
            _step(
                "お名前は何ですか？",
                (),
                "Qual é o seu nome?",
                "What is your name?",
                accept_any=True,
            ),
            _step(
                "どこから来ましたか？",
                (),
                "De onde você é?",
                "Where are you from?",
                accept_any=True,
            ),
            _step(
                "暇な時間に何をするのが好きですか？",
                (),
                "O que você gosta de fazer no tempo livre?",
                "What do you like to do in your free time?",
                accept_any=True,
            ),
            _step(
                "どうして日本語を勉強していますか？",
                (),
                "Por que você está aprendendo japonês?",
                "Why are you learning Japanese?",
                accept_any=True,
            ),
        ),
        repair=_REPAIR["ja"]["text"],
        repair_translation=_t("ja"),
        closing="答えていただきありがとうございました！また次回。",
        closing_translation={
            "pt-BR": "Obrigado pelas respostas! Até a próxima.",
            "en-US": "Thank you for your answers! See you next time.",
        },
        target_phrases=(
            "こんにちは！お元気ですか？",
            "私の名前は…",
            "…から来ました。",
            "…が好きです。",
            "…から勉強しています。",
        ),
    ),
    "zh": Script(
        key="introduction",
        stage=1,
        steps=(
            _step(
                "你好！我们来练习一个简短的面试。你今天好吗？",
                (),
                "Olá! Vamos praticar uma entrevista curta. Como você está hoje?",
                "Hello! Let's practice a short interview. How are you today?",
                accept_any=True,
            ),
            _step(
                "你叫什么名字？", (), "Qual é o seu nome?", "What is your name?", accept_any=True
            ),
            _step("你从哪里来？", (), "De onde você é?", "Where are you from?", accept_any=True),
            _step(
                "你空闲时间喜欢做什么？",
                (),
                "O que você gosta de fazer no tempo livre?",
                "What do you like to do in your free time?",
                accept_any=True,
            ),
            _step(
                "你为什么学习中文？",
                (),
                "Por que você está aprendendo chinês?",
                "Why are you learning Chinese?",
                accept_any=True,
            ),
        ),
        repair=_REPAIR["zh"]["text"],
        repair_translation=_t("zh"),
        closing="谢谢你的回答！下次见。",
        closing_translation={
            "pt-BR": "Obrigado pelas respostas! Até a próxima.",
            "en-US": "Thank you for your answers! See you next time.",
        },
        target_phrases=("你好！你好吗？", "我叫…", "我从…来。", "我喜欢…", "我学习中文因为…"),
    ),
}

SCRIPTS: dict[int, dict[str, Script]] = {0: _FIRST_WORDS, 1: _INTRO}

STAGE_KEYS: dict[int, str] = {0: "first_words", 1: "introduction"}


def script_for(stage: int, base_language: str) -> Script | None:
    return SCRIPTS.get(stage, {}).get(base_language)


def translate(text: dict[str, str], ui_language: str) -> str | None:
    """Tradução na língua da interface; fallback pt-BR (nunca inglês)."""
    if ui_language in text:
        return text[ui_language]
    base = ui_language.split("-", 1)[0].lower()
    for locale, value in text.items():
        if locale.split("-", 1)[0].lower() == base:
            return value
    return text.get("pt-BR")
