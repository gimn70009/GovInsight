"""Normalize deadline presentation and urgency scores from the analysis date."""

import re
from datetime import date, datetime, timedelta, timezone

from app.domains.analysis.schemas.result import OpportunityDimensionType
from app.domains.analysis.workflow.agent import AgentAnalysis
from app.domains.analysis.workflow.deadlines import (
    has_calendar_date,
    normalize_deadline_presentation,
    resolve_application_deadline,
)


def _normalize_urgency_score(
    candidate: AgentAnalysis,
    analysis_date: date | None = None,
) -> None:
    candidate.draft.comparison_summary.application_deadline = normalize_deadline_presentation(
        candidate.draft.comparison_summary.application_deadline,
    )
    urgency = next(
        (
            dimension
            for dimension in candidate.draft.opportunity.dimensions
            if dimension.type == OpportunityDimensionType.URGENCY
        ),
        None,
    )
    if urgency is None:
        return
    deadline = candidate.schedule.end if candidate.schedule else resolve_application_deadline(
        candidate.draft.comparison_summary.application_deadline, urgency.reason,
    )
    if deadline is not None:
        today = analysis_date or datetime.now(timezone(timedelta(hours=9))).date()
        remaining_days = (deadline - today).days
        deadline_text = f"{deadline.year}년 {deadline.month}월 {deadline.day}일"
        if remaining_days < 0:
            urgency.score = 0
            urgency.reason = (
                f"신청 마감일은 {deadline_text}이며, "
                f"{today.year}년 {today.month}월 {today.day}일 분석 기준 마감 지남 상태입니다."
            )
            return
        urgency.score = _urgency_score(remaining_days)
        # The parsed deadline owns the status; never append stale model claims of closure.
        urgency.reason = (
            f"신청 마감일은 {deadline_text}이며 분석일 기준 남은 {remaining_days}일입니다."
        )
        return
    # An unresolved date must not turn a model's stale closure wording into a
    # deterministic eligibility rejection, or reuse days belonging to another date.
    if (
        has_calendar_date(candidate.draft.comparison_summary.application_deadline)
        or has_calendar_date(urgency.reason)
        or "마감 지남" in urgency.reason
    ):
        if _has_no_company_action(urgency.reason):
            urgency.score = 0
            urgency.reason = "회사 행동 없음이며, 신청 마감일은 기한 미확인 상태입니다."
        else:
            urgency.score = 10
            urgency.reason = "신청 마감일을 명확히 확인하지 못해 기한 미확인 상태입니다."
        return
    expected_score = _expected_urgency_score(urgency.reason)
    if expected_score is None:
        original_reason = urgency.reason.strip()
        urgency.score = 10
        urgency.reason = "원문에서 신청 기한을 확인하지 못해 기한 미확인 상태입니다."
        if original_reason:
            urgency.reason += f" {original_reason}"
        return
    if urgency.score == expected_score:
        return
    urgency.score = expected_score


def _expected_urgency_score(reason: str) -> int | None:
    if _has_no_company_action(reason):
        return 0
    if "마감 지남" in reason:
        return 0
    if "기한 미확인" in reason:
        return 10
    if any(keyword in reason for keyword in ("선착순", "예산 소진")):
        return 70
    remaining_days = re.search(r"남은\s*(\d+)\s*일", reason)
    if remaining_days:
        return _urgency_score(int(remaining_days.group(1)))
    return None


def _has_no_company_action(reason: str) -> bool:
    if "회사 행동 없음" in reason:
        return True
    return bool(
        re.search(
            r"(?:수행해야|취해야|해야)\s*할?\s*행동[^.]{0,40}(?:없|않)",
            reason,
        )
    )


def _urgency_score(remaining_days: int) -> int:
    if remaining_days <= 2:
        return 100
    if remaining_days <= 5:
        return 90
    if remaining_days <= 7:
        return 80
    if remaining_days <= 14:
        return 65
    if remaining_days <= 21:
        return 50
    if remaining_days <= 30:
        return 35
    if remaining_days <= 45:
        return 20
    return 10
