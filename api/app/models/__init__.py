"""Modelos registrados na metadata (importados pelo Alembic)."""

from .analytics import WebVital
from .certificates import Certificate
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
    UserDeckCard,
    UserLessonProgress,
)
from .gamification import (
    UserBadge,
    UserCardSRS,
    UserDailyStat,
    UserGamification,
    UserLeagueWeek,
    UserMission,
    UserSRSItem,
    UserStreakDay,
)
from .interview import InterviewRecording, InterviewSession, InterviewTurn, Resume
from .notifications import PushSubscription, UserNotification
from .program import (
    CurriculumDocument,
    ExerciseGradeCache,
    GenerationJob,
    LearningProgram,
    UserErrorNote,
    UserExerciseAttempt,
)
from .provider import ProviderCredential, ProviderRoute
from .user import AuthSession, Invite, User

__all__ = [
    "AuthSession",
    "Certificate",
    "ContentOutbox",
    "CurriculumDocument",
    "Deck",
    "DeckItem",
    "Exercise",
    "ExerciseGradeCache",
    "GenerationJob",
    "InterviewRecording",
    "InterviewSession",
    "InterviewTurn",
    "Invite",
    "Item",
    "ItemTranslation",
    "LearningProgram",
    "Lesson",
    "OutboxEventType",
    "ProviderCredential",
    "PushSubscription",
    "ProviderRoute",
    "Resume",
    "Unit",
    "User",
    "UserBadge",
    "UserCardSRS",
    "UserDeckCard",
    "UserErrorNote",
    "UserDailyStat",
    "UserExerciseAttempt",
    "UserGamification",
    "UserLeagueWeek",
    "UserLessonProgress",
    "UserMission",
    "UserNotification",
    "UserSRSItem",
    "UserStreakDay",
    "WebVital",
]
