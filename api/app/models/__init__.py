"""Modelos registrados na metadata (importados pelo Alembic)."""

from .analytics import WebVital
from .content import (
    ContentOutbox,
    Deck,
    DeckItem,
    Exercise,
    Item,
    ItemTranslation,
    Lesson,
    OutboxEventType,
    Unit,
    UserLessonProgress,
)
from .gamification import (
    UserBadge,
    UserDailyStat,
    UserGamification,
    UserLeagueWeek,
    UserMission,
    UserSRSItem,
    UserStreakDay,
)
from .program import (
    CurriculumDocument,
    GenerationJob,
    LearningProgram,
    UserExerciseAttempt,
)
from .provider import ProviderCredential, ProviderRoute
from .user import AuthSession, Invite, User

__all__ = [
    "AuthSession",
    "ContentOutbox",
    "CurriculumDocument",
    "Deck",
    "DeckItem",
    "Exercise",
    "GenerationJob",
    "Invite",
    "Item",
    "ItemTranslation",
    "LearningProgram",
    "Lesson",
    "OutboxEventType",
    "ProviderCredential",
    "ProviderRoute",
    "Unit",
    "User",
    "UserBadge",
    "UserDailyStat",
    "UserExerciseAttempt",
    "UserGamification",
    "UserLeagueWeek",
    "UserLessonProgress",
    "UserMission",
    "UserSRSItem",
    "UserStreakDay",
    "WebVital",
]
