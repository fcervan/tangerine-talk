"""Painel inicial: um endpoint que entrega tudo o que a home mostra.

A ideia é o front não orquestrar cinco chamadas nem recalcular progresso:
`/me/dashboard` reaproveita os helpers da trilha e da gamificação e devolve
os números já no formato dos cards.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta

from fastapi import APIRouter
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth.deps import CurrentUser, SessionDep
from ..content.mastery import lesson_mastery
from ..content.router import (
    _completed_ids,
    _current_lesson,
    _exercise_counts,
    _published_units,
    _unit_statuses,
)
from ..gamification import service as gamification_service
from ..gamification.schemas import BadgeSlug, LeagueTier, MissionType
from ..models import (
    Exercise,
    Lesson,
    User,
    UserBadge,
    UserDailyStat,
    UserExerciseAttempt,
    UserGamification,
)
from ..models.constants import EXERCISE_TYPE_TO_SKILL
from .schemas import (
    DashboardBadgeOut,
    DashboardLeagueEntryOut,
    DashboardLeagueOut,
    DashboardLessonOut,
    DashboardMissionOut,
    DashboardNextLessonOut,
    DashboardOut,
    DashboardSkillOut,
    DashboardStreakOut,
    DashboardUnitOut,
    DashboardXpOut,
    WeekXpOut,
)

router = APIRouter(tags=["dashboard"])

LEAGUE_PROMOTION_SLOTS = 3


def _today() -> date:
    return datetime.now(UTC).date()


async def _attempted_by_lesson(
    session: AsyncSession, user_id: uuid.UUID
) -> dict[uuid.UUID, int]:
    rows = await session.execute(
        select(
            UserExerciseAttempt.lesson_id,
            func.count(func.distinct(UserExerciseAttempt.exercise_id)),
        )
        .where(UserExerciseAttempt.user_id == user_id)
        .group_by(UserExerciseAttempt.lesson_id)
    )
    return {lesson_id: int(count) for lesson_id, count in rows.all()}


async def _next_skill(
    session: AsyncSession, user_id: uuid.UUID, lesson_id: uuid.UUID
) -> str | None:
    """Habilidade do primeiro exercício da lição ainda não tentado."""
    exercises = (
        await session.execute(
            select(Exercise.id, Exercise.skill, Exercise.type)
            .where(Exercise.lesson_id == lesson_id)
            .order_by(Exercise.order_index)
        )
    ).all()
    attempted = set(
        await session.scalars(
            select(UserExerciseAttempt.exercise_id).where(
                UserExerciseAttempt.user_id == user_id,
                UserExerciseAttempt.lesson_id == lesson_id,
            )
        )
    )
    for exercise_id, skill, exercise_type in exercises:
        if exercise_id in attempted:
            continue
        return skill or EXERCISE_TYPE_TO_SKILL.get(exercise_type)
    return None


async def _skill_progress(
    session: AsyncSession, user_id: uuid.UUID, lessons: list[Lesson]
) -> dict[uuid.UUID, list[tuple[str, int, int]]]:
    """Exercícios por habilidade e quantos já foram tentados, por lição."""
    lesson_ids = [lesson.id for lesson in lessons]
    if not lesson_ids:
        return {}
    rows = await session.execute(
        select(Exercise.id, Exercise.lesson_id, Exercise.skill, Exercise.type).where(
            Exercise.lesson_id.in_(lesson_ids)
        )
    )
    skill_of: dict[uuid.UUID, tuple[uuid.UUID, str]] = {}
    totals: dict[uuid.UUID, dict[str, int]] = {}
    for exercise_id, lesson_id, skill, exercise_type in rows.all():
        effective = skill or EXERCISE_TYPE_TO_SKILL.get(exercise_type)
        if effective is None:
            continue
        skill_of[exercise_id] = (lesson_id, effective)
        totals.setdefault(lesson_id, {})
        totals[lesson_id][effective] = totals[lesson_id].get(effective, 0) + 1

    attempted = set(
        await session.scalars(
            select(UserExerciseAttempt.exercise_id).where(
                UserExerciseAttempt.user_id == user_id,
                UserExerciseAttempt.lesson_id.in_(lesson_ids),
            )
        )
    )
    done: dict[uuid.UUID, dict[str, int]] = {}
    for exercise_id in attempted:
        entry = skill_of.get(exercise_id)
        if entry is None:
            continue
        lesson_id, effective = entry
        done.setdefault(lesson_id, {})
        done[lesson_id][effective] = done[lesson_id].get(effective, 0) + 1

    order = {
        skill: index
        for index, skill in enumerate(("speaking", "listening", "writing", "testing"))
    }
    return {
        lesson_id: [
            (skill, total, done.get(lesson_id, {}).get(skill, 0))
            for skill, total in sorted(
                by_skill.items(), key=lambda row: order.get(row[0], len(order))
            )
        ]
        for lesson_id, by_skill in totals.items()
    }


@router.get("/me/dashboard", response_model=DashboardOut)
async def dashboard(user: CurrentUser, session: SessionDep) -> DashboardOut:
    """Resumo completo da home do usuário autenticado."""
    today = _today()
    gam = await gamification_service.get_or_create_gamification(session, user.id)
    await gamification_service.ensure_weekly_league(session, gam)
    stat = await gamification_service.get_or_create_daily_stat(session, user.id, today)

    # ── XP da semana (segunda → domingo) ────────────────────────────────
    week_start = today - timedelta(days=today.weekday())
    week_end = week_start + timedelta(days=6)
    week_rows = list(
        await session.scalars(
            select(UserDailyStat).where(
                UserDailyStat.user_id == user.id,
                UserDailyStat.day >= week_start,
                UserDailyStat.day <= week_end,
            )
        )
    )
    xp_by_day = {row.day: row.xp for row in week_rows}
    week = [
        WeekXpOut(day=week_start + timedelta(days=offset), xp=xp_by_day.get(
            week_start + timedelta(days=offset), 0
        ))
        for offset in range(7)
    ]

    # ── Trilha e progresso por exercício ────────────────────────────────
    target = user.target_language
    units = await _published_units(session, target, user.id) if target else []
    unit_ids = [unit.id for unit in units]
    lessons = (
        list(
            await session.scalars(
                select(Lesson)
                .where(Lesson.unit_id.in_(unit_ids), Lesson.is_published.is_(True))
                .order_by(Lesson.order_index)
            )
        )
        if unit_ids
        else []
    )
    lessons_by_unit: dict[uuid.UUID, list[Lesson]] = {}
    for lesson in lessons:
        lessons_by_unit.setdefault(lesson.unit_id, []).append(lesson)
    completed = await _completed_ids(session, user.id, [lesson.id for lesson in lessons])
    counts = await _exercise_counts(session, [lesson.id for lesson in lessons])
    done_map = await _attempted_by_lesson(session, user.id)
    statuses = _unit_statuses(units, lessons_by_unit, completed)
    mastery = await lesson_mastery(session, user.id, lessons, completed, counts)
    skill_progress = await _skill_progress(session, user.id, lessons)

    # Lição atual: a primeira lição não concluída de uma unidade aberta.
    current_lesson, current_unit = _current_lesson(
        units, lessons_by_unit, statuses, completed, counts
    )
    current_id = current_lesson.id if current_lesson is not None else None

    # Sem lição pendente: mostra a última unidade como referência.
    if current_unit is None and units:
        current_unit = units[-1]

    dashboard_lessons: list[DashboardLessonOut] = []
    if current_unit is not None:
        for lesson in lessons_by_unit.get(current_unit.id, []):
            if lesson.id in completed:
                status = "completed"
            elif lesson.id == current_id:
                status = "current"
            else:
                status = "locked"
            dashboard_lessons.append(
                DashboardLessonOut(
                    id=lesson.id,
                    title=lesson.title,
                    status=status,
                    exercise_total=counts.get(lesson.id, 0),
                    exercise_done=min(done_map.get(lesson.id, 0), counts.get(lesson.id, 0)),
                    stars=mastery[lesson.id].stars if lesson.id in mastery else 0,
                    accuracy=mastery[lesson.id].accuracy if lesson.id in mastery else None,
                    skills=[
                        DashboardSkillOut(skill=skill, total=total, done=done)
                        for skill, total, done in skill_progress.get(lesson.id, [])
                    ],
                )
            )

    next_lesson = DashboardNextLessonOut()
    if current_id is not None:
        next_lesson = DashboardNextLessonOut(
            lesson_id=current_id,
            skill=await _next_skill(session, user.id, current_id),
        )

    # ── Missões (progresso vem dos contadores do dia) ───────────────────
    missions = await gamification_service.generate_daily_missions(session, user.id)
    mission_progress = {
        MissionType.CARDS_STREAK.value: stat.cards_streak_max,
        MissionType.SPEAKING_OK.value: stat.speaking_ok,
        MissionType.WRITE_WORDS.value: stat.words_written,
    }

    # ── Selos (catálogo completo, conquistados ou não) ──────────────────
    earned = {
        badge.slug: badge
        for badge in await session.scalars(
            select(UserBadge).where(UserBadge.user_id == user.id)
        )
    }
    badges = [
        DashboardBadgeOut(
            slug=BadgeSlug(slug),
            earned=slug in earned,
            earned_at=earned[slug].earned_at if slug in earned else None,
        )
        for slug in gamification_service.BADGE_CATALOG
        if slug in {member.value for member in BadgeSlug}
    ]

    # ── Liga: todos os usuários reais da mesma divisão na semana ────────
    league_rows = (
        await session.execute(
            select(UserGamification, User.name)
            .join(User, User.id == UserGamification.user_id)
            .where(
                UserGamification.league_tier == gam.league_tier,
                UserGamification.league_week_start == gam.league_week_start,
            )
            .order_by(UserGamification.league_xp_this_week.desc(), User.name)
            .limit(50)
        )
    ).all()
    entries = [
        DashboardLeagueEntryOut(
            user_id=str(row.user_id),
            name=name,
            xp=row.league_xp_this_week,
            rank=index + 1,
            me=row.user_id == user.id,
        )
        for index, (row, name) in enumerate(league_rows)
    ]
    my_rank = next((entry.rank for entry in entries if entry.me), None)

    await session.commit()

    return DashboardOut(
        user_name=user.name,
        ui_language=user.ui_language,
        target_language=user.target_language,
        study_languages=list(user.study_languages or []),
        streak=DashboardStreakOut(
            current=gam.current_streak, longest=gam.longest_streak
        ),
        xp=DashboardXpOut(
            today=stat.xp,
            goal=gam.daily_goal_xp,
            week_total=sum(item.xp for item in week),
            week=week,
        ),
        unit=(
            DashboardUnitOut(
                id=current_unit.id,
                title=current_unit.title,
                level=current_unit.level,
                number=next(
                    (index + 1 for index, unit in enumerate(units) if unit.id == current_unit.id),
                    1,
                ),
            )
            if current_unit is not None
            else None
        ),
        lessons=dashboard_lessons,
        next_lesson=next_lesson,
        missions=[
            DashboardMissionOut(
                id=mission.id,
                type=MissionType(mission.type),
                target=mission.target,
                progress=min(
                    mission_progress.get(mission.type, mission.progress),
                    mission.target,
                ),
                completed=mission_progress.get(mission.type, mission.progress)
                >= mission.target,
                xp_reward=mission.xp_reward,
            )
            for mission in missions
        ],
        badges=badges,
        league=DashboardLeagueOut(
            season=gamification_service.season_info(gam.league_week_start)[0]
            if gam.league_week_start
            else 1,
            season_week=gamification_service.season_info(gam.league_week_start)[1]
            if gam.league_week_start
            else 1,
            tier=LeagueTier(gam.league_tier),
            rank=my_rank,
            promotion_slots=LEAGUE_PROMOTION_SLOTS,
            entries=entries,
        ),
    )
