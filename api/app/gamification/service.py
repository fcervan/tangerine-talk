"""Lógica de gamificação: XP, streak, SRS, selos, ligas, missões."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import (
    UserBadge,
    UserCardSRS,
    UserDailyStat,
    UserExerciseAttempt,
    UserGamification,
    UserLeagueWeek,
    UserMission,
    UserSRSItem,
    UserStreakDay,
)
from ..models.base import utcnow, uuid7
from ..notifications.service import notify
from .schemas import MissionType

XP_PER_LEVEL = 100
# XP por exercício correto e por carta revisada (o que a tela mostra).
XP_PER_EXERCISE = 10
XP_PER_CARD = 5
STREAK_BADGES = {7: "streak_7", 30: "streak_30", 100: "streak_100"}
CONV_BADGES = {1: "conversations_1", 25: "conversations_25", 50: "conversations_50"}
FIRST_BADGES = ["first_lesson", "first_deck", "week_league_win"]

# Catálogo exibido na home (inclui os selos ainda não conquistados).
# A ordem é a dos cards: os quatro do redesign vêm primeiro.
BADGE_CATALOG: tuple[str, ...] = (
    "streak_7",
    "conversations_1",
    "cards_100",
    "listening_sharp",
    "first_lesson",
    "first_deck",
    "streak_30",
    "streak_100",
    "conversations_25",
    "conversations_50",
    "week_league_win",
)


def _today() -> date:
    return datetime.now(UTC).date()


def _week_start(d: date) -> date:
    return d - timedelta(days=d.weekday())


def _level_from_xp(xp: int) -> int:
    return max(1, xp // XP_PER_LEVEL + 1)


async def get_or_create_gamification(session: AsyncSession, user_id: uuid.UUID) -> UserGamification:
    """Busca ou cria o registro de gamificação do usuário."""
    result = await session.scalar(
        select(UserGamification).where(UserGamification.user_id == user_id)
    )
    if result is not None:
        return result
    g = UserGamification(id=uuid7(), user_id=user_id)
    session.add(g)
    await session.flush()
    return g


async def get_or_create_daily_stat(
    session: AsyncSession, user_id: uuid.UUID, day: date | None = None
) -> UserDailyStat:
    """Contadores do dia (XP, cartas, palavras…) — cria na primeira leitura."""
    current = day or _today()
    existing = await session.scalar(
        select(UserDailyStat).where(
            UserDailyStat.user_id == user_id, UserDailyStat.day == current
        )
    )
    if existing is not None:
        return existing
    stat = UserDailyStat(id=uuid7(), user_id=user_id, day=current)
    session.add(stat)
    await session.flush()
    return stat


async def bump_daily(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    xp: int = 0,
    minutes: int = 0,
    lessons: int = 0,
    cards: int = 0,
    speaking_ok: int = 0,
    words: int = 0,
    cards_streak: int = 0,
) -> UserDailyStat:
    """Soma contadores no dia atual e devolve o registro atualizado."""
    stat = await get_or_create_daily_stat(session, user_id)
    stat.xp += xp
    stat.minutes += minutes
    stat.lessons_completed += lessons
    stat.cards_reviewed += cards
    stat.speaking_ok += speaking_ok
    stat.words_written += words
    if cards_streak > stat.cards_streak_max:
        stat.cards_streak_max = cards_streak
    await session.flush()
    return stat


async def ensure_streak_day(
    session: AsyncSession, user_id: uuid.UUID, minutes: int = 0, lessons: int = 0
) -> UserStreakDay:
    """Garante registro de streak para hoje."""
    today = _today()
    existing = await session.scalar(
        select(UserStreakDay).where(UserStreakDay.user_id == user_id, UserStreakDay.day == today)
    )
    if existing:
        existing.minutes += minutes
        existing.lessons_completed += lessons
        return existing
    sd = UserStreakDay(
        id=uuid7(), user_id=user_id, day=today, minutes=minutes, lessons_completed=lessons
    )
    session.add(sd)
    return sd


async def update_streak(session: AsyncSession, gam: UserGamification) -> bool:
    """Atualiza streak baseado no último dia de prática. Retorna True se streak aumentou."""
    today = _today()
    if gam.last_streak_date == today:
        return False

    if gam.last_streak_date is None:
        # primeiro dia
        gam.current_streak = 1
        gam.longest_streak = max(gam.longest_streak, 1)
        gam.last_streak_date = today
        return True

    yesterday = today - timedelta(days=1)
    if gam.last_streak_date == yesterday:
        # continua streak
        gam.current_streak += 1
        gam.longest_streak = max(gam.longest_streak, gam.current_streak)
        gam.last_streak_date = today
        return True

    if gam.last_streak_date < yesterday:
        # streak quebrado
        gam.current_streak = 1
        gam.last_streak_date = today
        return True

    return False


async def check_streak_badges(session: AsyncSession, gam: UserGamification) -> list[UserBadge]:
    """Verifica e concede selos de streak."""
    new_badges: list[UserBadge] = []
    for days, slug in STREAK_BADGES.items():
        if gam.current_streak >= days:
            existing = await session.scalar(
                select(UserBadge).where(UserBadge.user_id == gam.user_id, UserBadge.slug == slug)
            )
            if not existing:
                badge = UserBadge(
                    id=uuid7(),
                    user_id=gam.user_id,
                    slug=slug,
                    meta={"streak_at_earned": gam.current_streak},
                )
                session.add(badge)
                new_badges.append(badge)
    return new_badges


async def check_conversation_badges(
    session: AsyncSession, gam: UserGamification
) -> list[UserBadge]:
    """Verifica e concede selos de conversas."""
    new_badges: list[UserBadge] = []
    for count, slug in CONV_BADGES.items():
        if gam.total_conversations >= count:
            existing = await session.scalar(
                select(UserBadge).where(UserBadge.user_id == gam.user_id, UserBadge.slug == slug)
            )
            if not existing:
                badge = UserBadge(
                    id=uuid7(),
                    user_id=gam.user_id,
                    slug=slug,
                    meta={"conversations_at_earned": gam.total_conversations},
                )
                session.add(badge)
                new_badges.append(badge)
    return new_badges


async def check_first_badges(
    session: AsyncSession, gam: UserGamification, badge_slug: str
) -> list[UserBadge]:
    """Verifica selos únicos (first_lesson, first_deck, week_league_win)."""
    if badge_slug not in FIRST_BADGES:
        return []
    existing = await session.scalar(
        select(UserBadge).where(UserBadge.user_id == gam.user_id, UserBadge.slug == badge_slug)
    )
    if not existing:
        badge = UserBadge(id=uuid7(), user_id=gam.user_id, slug=badge_slug, meta={})
        session.add(badge)
        return [badge]
    return []


def sm2_next(
    ease_factor: float, interval_days: int, repetitions: int, quality: int
) -> tuple[float, int, int, date]:
    """Algoritmo SM-2 simplificado. Quality: 0-5 (5 = perfeito)."""
    if quality < 3:
        # Falhou: reseta
        return 2.5, 0, 0, _today()

    if repetitions == 0:
        new_interval = 1
    elif repetitions == 1:
        new_interval = 6
    else:
        new_interval = round(interval_days * ease_factor)

    # Ajusta ease factor
    new_ef = ease_factor + (0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02))
    new_ef = max(1.3, new_ef)

    next_due = _today() + timedelta(days=new_interval)
    return new_ef, new_interval, repetitions + 1, next_due


async def update_srs(
    session: AsyncSession,
    user_id: uuid.UUID,
    item_id: uuid.UUID,
    quality: int,  # 0-5
) -> UserSRSItem:
    """Atualiza item SRS após revisão."""
    result = await session.scalar(
        select(UserSRSItem).where(UserSRSItem.user_id == user_id, UserSRSItem.item_id == item_id)
    )
    _today()
    if result is None:
        ef, interval, reps, due = sm2_next(2.5, 0, 0, quality)
        srs = UserSRSItem(
            id=uuid7(),
            user_id=user_id,
            item_id=item_id,
            interval_days=interval,
            ease_factor=ef,
            repetitions=reps,
            due_date=due,
            last_quality=quality,
            last_reviewed_at=utcnow(),
        )
        session.add(srs)
        return srs

    ef, interval, reps, due = sm2_next(
        result.ease_factor, result.interval_days, result.repetitions, quality
    )
    result.ease_factor = ef
    result.interval_days = interval
    result.repetitions = reps
    result.due_date = due
    result.last_quality = quality
    result.last_reviewed_at = utcnow()
    return result


async def update_card_srs(
    session: AsyncSession,
    user_id: uuid.UUID,
    card_id: uuid.UUID,
    quality: int,  # 0-5
) -> UserCardSRS:
    """Atualiza o SM-2 de uma carta de baralho próprio."""
    result = await session.scalar(
        select(UserCardSRS).where(
            UserCardSRS.user_id == user_id, UserCardSRS.card_id == card_id
        )
    )
    if result is None:
        ef, interval, reps, due = sm2_next(2.5, 0, 0, quality)
        srs = UserCardSRS(
            id=uuid7(),
            user_id=user_id,
            card_id=card_id,
            interval_days=interval,
            ease_factor=ef,
            repetitions=reps,
            due_date=due,
            last_quality=quality,
            last_reviewed_at=utcnow(),
        )
        session.add(srs)
        return srs

    ef, interval, reps, due = sm2_next(
        result.ease_factor, result.interval_days, result.repetitions, quality
    )
    result.ease_factor = ef
    result.interval_days = interval
    result.repetitions = reps
    result.due_date = due
    result.last_quality = quality
    result.last_reviewed_at = utcnow()
    return result


async def get_due_srs(
    session: AsyncSession, user_id: uuid.UUID, limit: int = 50
) -> Sequence[UserSRSItem]:
    """Busca itens vencidos para revisão."""
    today = _today()
    result = await session.scalars(
        select(UserSRSItem)
        .where(UserSRSItem.user_id == user_id, UserSRSItem.due_date <= today)
        .order_by(UserSRSItem.due_date)
        .limit(limit)
    )
    return list(result)


async def add_xp(
    session: AsyncSession, gam: UserGamification, xp: int
) -> tuple[int, int, list[UserBadge]]:
    """Adiciona XP e retorna (novo_xp, novo_level, novos_selos)."""
    gam.xp += xp
    gam.level = _level_from_xp(gam.xp)
    if xp:
        await bump_daily(session, gam.user_id, xp=xp)
    new_badges: list[UserBadge] = []
    # Selos de nível podem ser adicionados aqui no futuro
    return gam.xp, gam.level, new_badges


async def add_minutes_today(session: AsyncSession, gam: UserGamification, minutes: int) -> bool:
    """Adiciona minutos de prática hoje. Retorna True se meta diária atingida."""
    today = _today()
    if gam.last_minutes_date != today:
        gam.minutes_today = 0
        gam.last_minutes_date = today
    gam.minutes_today += minutes
    return gam.minutes_today >= gam.daily_goal_minutes


async def record_lesson_completion(
    session: AsyncSession,
    user_id: uuid.UUID,
    xp_earned: int,
) -> tuple[UserGamification, list[UserBadge]]:
    """Processa conclusão de lição: XP, streak, contadores, selos."""
    gam = await get_or_create_gamification(session, user_id)

    # Streak
    await update_streak(session, gam)

    # Contadores
    gam.total_lessons_completed += 1

    # XP (o bônus também conta na liga, como os XP dos exercícios)
    _, _, _ = await add_xp(session, gam, xp_earned)
    await add_league_xp(session, gam, xp_earned)

    # Streak badges
    streak_badges = await check_streak_badges(session, gam)

    # First lesson badge
    first_badges = await check_first_badges(session, gam, "first_lesson")

    # Streak day (minutos continuam só como estatística)
    await ensure_streak_day(session, user_id, minutes=0, lessons=1)
    await bump_daily(session, user_id, lessons=1)

    await session.flush()
    return gam, streak_badges + first_badges


async def record_conversation(session: AsyncSession, user_id: uuid.UUID) -> list[UserBadge]:
    """Registra uma conversa com tutor."""
    gam = await get_or_create_gamification(session, user_id)
    gam.total_conversations += 1
    badges = await check_conversation_badges(session, gam)
    await session.flush()
    return badges


async def record_flashcard_review(session: AsyncSession, user_id: uuid.UUID) -> None:
    """Registra revisão de flashcard."""
    gam = await get_or_create_gamification(session, user_id)
    gam.total_flashcards_reviewed += 1
    await bump_daily(session, user_id, cards=1)
    await check_milestone_badges(session, gam)
    await session.flush()


async def award_badge(
    session: AsyncSession, user_id: uuid.UUID, slug: str, meta: dict[str, Any] | None = None
) -> UserBadge | None:
    """Concede um selo uma única vez (idempotente)."""
    existing = await session.scalar(
        select(UserBadge).where(UserBadge.user_id == user_id, UserBadge.slug == slug)
    )
    if existing is not None:
        return None
    badge = UserBadge(id=uuid7(), user_id=user_id, slug=slug, meta=meta or {})
    session.add(badge)
    return badge


async def check_milestone_badges(
    session: AsyncSession, gam: UserGamification
) -> list[UserBadge]:
    """Selos de marcos: 100 cartas e 25 escutas com boa nota."""
    new: list[UserBadge] = []
    if gam.total_flashcards_reviewed >= 100:
        badge = await award_badge(
            session,
            gam.user_id,
            "cards_100",
            {"cards_at_earned": gam.total_flashcards_reviewed},
        )
        if badge:
            new.append(badge)
    listening = await session.scalar(
        select(func.count())
        .select_from(UserExerciseAttempt)
        .where(
            UserExerciseAttempt.user_id == gam.user_id,
            UserExerciseAttempt.skill == "listening",
            (UserExerciseAttempt.is_correct.is_(True))
            | (UserExerciseAttempt.score >= 80),
        )
    )
    if (listening or 0) >= 25:
        badge = await award_badge(
            session, gam.user_id, "listening_sharp", {"listening_at_earned": listening}
        )
        if badge:
            new.append(badge)
    return new


async def record_card_result(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    correct: bool,
    streak: int,
) -> tuple[int, UserDailyStat, list[UserBadge]]:
    """Registra uma carta revisada: XP, contadores e selos.

    `streak` é a sequência de acertos da sessão (usada pela missão
    "acerte 10 cartas seguidas").
    """
    gam = await get_or_create_gamification(session, user_id)
    gam.total_flashcards_reviewed += 1
    xp = XP_PER_CARD
    await add_xp(session, gam, xp)
    stat = await bump_daily(session, user_id, cards=1, cards_streak=streak)
    badges = await check_milestone_badges(session, gam)
    await session.flush()
    return xp, stat, badges


LEAGUE_TIERS: tuple[str, ...] = ("bronze", "silver", "gold", "diamond")
# Temporada = 4 semanas; a contagem começa numa segunda-feira fixa.
SEASON_EPOCH = date(2026, 1, 5)
SEASON_WEEKS = 4
LEAGUE_PROMOTION_SLOTS = 3
# Recompensa de fim de semana por posição na liga (XP de temporada).
LEAGUE_REWARDS: tuple[int, ...] = (100, 60, 40)
LEAGUE_PARTICIPATION_XP = 10


def season_info(week_start: date) -> tuple[int, int]:
    """Número da temporada (1-based) e a semana dentro dela (1–4)."""
    offset = (week_start - SEASON_EPOCH).days // 7
    season = offset // SEASON_WEEKS + 1
    week_in_season = offset % SEASON_WEEKS + 1
    return season, week_in_season


def league_reward(rank: int | None) -> int:
    """XP de recompensa pela posição final (pódio ou participação)."""
    if rank is None:
        return 0
    if 1 <= rank <= len(LEAGUE_REWARDS):
        return LEAGUE_REWARDS[rank - 1]
    return LEAGUE_PARTICIPATION_XP


async def _settle_previous_league(
    session: AsyncSession, gam: UserGamification, week_start: date
) -> UserLeagueWeek | None:
    """Fecha a semana anterior: histórico, recompensa, promoção/queda.

    O rank é contado na hora: quantos colegas da mesma divisão têm mais XP.
    É aproximado (quem ainda não abriu o app nesta semana continua na contagem),
    mas nunca paga a recompensa duas vezes: `user_league_weeks` é único por
    usuário e semana.
    """
    existing = await session.scalar(
        select(UserLeagueWeek).where(
            UserLeagueWeek.user_id == gam.user_id,
            UserLeagueWeek.week_start == week_start,
        )
    )
    if existing is not None:
        return existing

    ahead = await session.scalar(
        select(func.count())
        .select_from(UserGamification)
        .where(
            UserGamification.league_tier == gam.league_tier,
            UserGamification.league_week_start == week_start,
            UserGamification.league_xp_this_week > gam.league_xp_this_week,
        )
    )
    rank = 1 + int(ahead or 0)
    tier_index = LEAGUE_TIERS.index(gam.league_tier)
    promoted = rank <= LEAGUE_PROMOTION_SLOTS and tier_index < len(LEAGUE_TIERS) - 1
    demoted = rank > 12 and tier_index > 0

    week = UserLeagueWeek(
        id=uuid7(),
        user_id=gam.user_id,
        week_start=week_start,
        tier=gam.league_tier,
        xp=gam.league_xp_this_week,
        rank=rank,
        promoted=promoted,
        demoted=demoted,
    )
    session.add(week)

    reward = league_reward(rank)
    if reward:
        gam.xp += reward
    await notify(
        session,
        gam.user_id,
        "league_week",
        rank=rank,
        reward=reward,
        tier=gam.league_tier,
        promoted=promoted,
        demoted=demoted,
        xp=gam.league_xp_this_week,
    )
    if promoted:
        gam.league_tier = LEAGUE_TIERS[tier_index + 1]
    elif demoted:
        gam.league_tier = LEAGUE_TIERS[tier_index - 1]
    return week


async def ensure_weekly_league(session: AsyncSession, gam: UserGamification) -> None:
    """Garante a liga da semana atual, fechando a anterior se preciso."""
    today = _today()
    week_start = _week_start(today)
    if gam.league_week_start == week_start:
        return
    if gam.league_week_start is not None:
        await _settle_previous_league(session, gam, gam.league_week_start)
    gam.league_week_start = week_start
    gam.league_xp_this_week = 0
    gam.league_rank = None


async def add_league_xp(session: AsyncSession, gam: UserGamification, xp: int) -> None:
    """Adiciona XP à liga semanal."""
    await ensure_weekly_league(session, gam)
    gam.league_xp_this_week += xp


async def generate_daily_missions(
    session: AsyncSession, user_id: uuid.UUID
) -> Sequence[UserMission]:
    """Gera missões do dia (ou retorna existentes)."""
    today = _today()
    existing = list(
        await session.scalars(
            select(UserMission).where(UserMission.user_id == user_id, UserMission.day == today)
        )
    )
    if existing:
        return existing

    # Missões da home: métricas diretas do dia (cartas, fala e escrita).
    mission_pool = [
        (MissionType.CARDS_STREAK, 10, 15),
        (MissionType.SPEAKING_OK, 5, 20),
        (MissionType.WRITE_WORDS, 50, 25),
    ]
    selected = mission_pool

    missions: list[UserMission] = []
    for mtype, target, xp_reward in selected:
        m = UserMission(
            id=uuid7(),
            user_id=user_id,
            day=today,
            type=mtype.value,
            target=target,
            xp_reward=xp_reward,
        )
        session.add(m)
        missions.append(m)
    await session.flush()
    return missions


async def sync_counter_missions(
    session: AsyncSession, user_id: uuid.UUID
) -> int:
    """Fecha as missões baseadas nos contadores de `user_daily_stats`.

    A home mostra o progresso dessas missões a partir dos contadores. Esta
    reconciliação grava o mesmo valor em `user_missions` e paga a recompensa
    uma única vez — antes o usuário via a missão concluída sem receber o XP.
    Retorna quantas missões foram concluídas nesta chamada.
    """
    stat = await get_or_create_daily_stat(session, user_id)
    progress_by_type = {
        MissionType.CARDS_STREAK.value: stat.cards_streak_max,
        MissionType.SPEAKING_OK.value: stat.speaking_ok,
        MissionType.WRITE_WORDS.value: stat.words_written,
    }
    missions = await generate_daily_missions(session, user_id)
    completed_now = 0
    gam: UserGamification | None = None
    for mission in missions:
        progress = progress_by_type.get(mission.type)
        if progress is None or mission.completed:
            continue
        mission.progress = min(mission.target, max(mission.progress, progress))
        if mission.progress < mission.target:
            continue
        mission.completed = True
        completed_now += 1
        if gam is None:
            gam = await get_or_create_gamification(session, user_id)
        await add_xp(session, gam, mission.xp_reward)
        await add_league_xp(session, gam, mission.xp_reward)
    await session.flush()
    return completed_now


async def update_mission_progress(
    session: AsyncSession,
    user_id: uuid.UUID,
    mission_type: MissionType,
    increment: int = 1,
) -> tuple[bool, list[UserBadge]]:
    """Atualiza progresso de missão e concede XP/badge se completada.

    Devolve `(atualizada, selos)`: `atualizada` é `False` quando não há missão
    desse tipo hoje (as missões do dia são sorteadas) ou quando ela já foi
    concluída.
    """
    today = _today()
    mission = await session.scalar(
        select(UserMission).where(
            UserMission.user_id == user_id,
            UserMission.day == today,
            UserMission.type == mission_type.value,
        )
    )
    if not mission or mission.completed:
        return False, []

    mission.progress = min(mission.target, mission.progress + increment)
    new_badges: list[UserBadge] = []
    if mission.progress >= mission.target and not mission.completed:
        mission.completed = True
        gam = await get_or_create_gamification(session, user_id)
        _, _, _ = await add_xp(session, gam, mission.xp_reward)
        await add_league_xp(session, gam, mission.xp_reward)
    await session.flush()
    return True, new_badges
