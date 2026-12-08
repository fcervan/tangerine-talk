"""Regras puras de gamificação: SRS (SM-2), nível, streak e liga semanal.

Essas funções não dependem de provedor de IA e concentram a matemática que
decide XP, revisão futura e ranking. Os testes rodam só com SQLite em memória.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.gamification.service import (
    XP_PER_LEVEL,
    _level_from_xp,
    _week_start,
    add_league_xp,
    ensure_weekly_league,
    get_or_create_gamification,
    sm2_next,
    update_streak,
)

from .helpers import make_user


def today() -> date:
    return datetime.now(UTC).date()


def test_sm2_acerto_usa_intervalos_fixos_nas_primeiras_revisoes() -> None:
    ef, interval, reps, due = sm2_next(2.5, 0, 0, 4)
    assert (interval, reps) == (1, 1)
    assert due == today() + timedelta(days=1)
    assert ef >= 2.5  # quality 4 mantém o fator; quality 5 o aumenta

    ef, interval, reps, due = sm2_next(ef, interval, reps, 5)
    assert (interval, reps) == (6, 2)
    assert due == today() + timedelta(days=6)


def test_sm2_revisao_madura_multiplica_pelo_fator_de_facilidade() -> None:
    ef, interval, reps, due = sm2_next(2.5, 6, 2, 5)
    assert interval == round(6 * 2.5)  # 15 dias
    assert reps == 3
    assert due == today() + timedelta(days=15)


def test_sm2_erro_reseta_intervalo_e_repeticao() -> None:
    ef, interval, reps, due = sm2_next(2.2, 30, 7, 2)
    assert (ef, interval, reps) == (2.5, 0, 0)
    assert due == today()


def test_sm2_nunca_deixa_o_fator_abaixo_do_minimo() -> None:
    ef, _, _, _ = sm2_next(1.3, 10, 5, 3)
    assert ef == 1.3


def test_nivel_cresce_a_cada_cem_xp() -> None:
    assert _level_from_xp(0) == 1
    assert _level_from_xp(XP_PER_LEVEL - 1) == 1
    assert _level_from_xp(XP_PER_LEVEL) == 2
    assert _level_from_xp(XP_PER_LEVEL * 3 + 5) == 4


def test_semana_comeca_na_segunda() -> None:
    wednesday = date(2026, 12, 9)
    assert _week_start(wednesday) == date(2026, 12, 7)
    assert _week_start(date(2026, 12, 7)) == date(2026, 12, 7)


async def test_streak_conta_dias_consecutivos_e_quebra_apos_um_dia(
    session: AsyncSession,
) -> None:
    user = await make_user(session, "streak@example.com")
    gam = await get_or_create_gamification(session, user.id)
    assert gam.current_streak == 0

    # Primeira prática.
    assert await update_streak(session, gam) is True
    assert gam.current_streak == 1
    # Repetir no mesmo dia não aumenta.
    assert await update_streak(session, gam) is False
    assert gam.current_streak == 1

    # Ontem conta como sequência.
    gam.last_streak_date = today() - timedelta(days=1)
    gam.current_streak = 4
    assert await update_streak(session, gam) is True
    assert gam.current_streak == 5
    assert gam.longest_streak == 5

    # Um dia perdido reinicia.
    gam.last_streak_date = today() - timedelta(days=2)
    gam.current_streak = 5
    assert await update_streak(session, gam) is True
    assert gam.current_streak == 1
    assert gam.longest_streak == 5


async def test_liga_zera_na_semana_nova_e_acumula_xp(session: AsyncSession) -> None:
    user = await make_user(session, "liga@example.com")
    gam = await get_or_create_gamification(session, user.id)

    gam.league_week_start = today() - timedelta(days=7)
    gam.league_xp_this_week = 120
    gam.league_rank = 3
    await ensure_weekly_league(session, gam)
    assert gam.league_week_start == _week_start(today())
    assert gam.league_xp_this_week == 0
    assert gam.league_rank is None

    await add_league_xp(session, gam, 10)
    await add_league_xp(session, gam, 5)
    assert gam.league_xp_this_week == 15
