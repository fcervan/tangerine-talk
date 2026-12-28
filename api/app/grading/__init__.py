"""Correção híbrida dos exercícios (determinística + juiz LLM)."""

from .service import GradeItem, GradeResult, grade_exercise

__all__ = ["GradeItem", "GradeResult", "grade_exercise"]
