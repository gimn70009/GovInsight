"""Detect and explain requests for action after the application deadline."""

import json
import re
from datetime import date, datetime, timedelta, timezone

from app.domains.analysis.schemas.result import OpportunityDimensionType
from app.domains.analysis.workflow.agent import AgentAnalysis
from app.domains.analysis.workflow.deadlines import resolve_application_deadline, single_event_date


def _application_expired(candidate: AgentAnalysis) -> bool:
    if candidate.schedule:
        return candidate.schedule.status == "CLOSED"
    return any(
        item.type == OpportunityDimensionType.URGENCY and "마감 지남" in item.reason
        for item in candidate.draft.opportunity.dimensions
    )


def _add_expired_notice_context(candidate: AgentAnalysis) -> None:
    if not _application_expired(candidate):
        return
    note = "접수가 종료된 공고로 현재 신규 신청은 불가능합니다."
    for section in candidate.draft.proposal.sections:
        if section.title != "이 공고에서 중요하게 볼 점":
            continue
        if re.search(r"접수[^.]{0,25}(?:종료|지났|불가)", section.body):
            return
        if len(note) + len(section.body) + 2 <= 1000:
            section.body = note + "\n\n" + section.body


# Match current action predicates, not an arbitrary "해야 합니다" after a notice keyword.
# In particular, "필요했습니다", "중요했던" and reviewing eligibility are not applications.
_CURRENT_ACTION = re.compile(
    r"(?:신청|접수|제출)(?:[을를이가은는]?\s*)"
    r"(?:해야\s*합니다|하세요|하시기\s*바랍니다|"
    r"할\s*(?:수\s*있습니다|필요가\s*있습니다|것을\s*권장합니다)|"
    r"(?:가능|권장)(?:합니다|하며|하고|하므로)|서둘러)"
    r"|(?:신청|접수|제출|발표)(?:(?!신청|접수|제출|발표).){0,60}?"
    r"준비.{0,25}?"
    r"(?:(?:중요|필요|권장)(?:합니다|하며|하고|하므로)|"
    r"해야\s*합니다|할\s*필요가\s*있습니다)"
)
_SCHEDULED_ACTION = re.compile(
    r"(?:신청|접수|제출|발표(?:평가)?|평가)(?:\s*(?:일정|기간))?"
    r"(?:[은는이가을를]\s*|\s+|(?=할\s*예정))"
    r"(?:[0-9년월일./:~()\s-]+(?:에\s*)?)?"
    r"(?:(?:진행|실시|개최|시작|종료)(?:될|할|을)\s*|할\s*)?"
    r"예정(?:입니다|이며|이므로|이고|되어\s*있습니다)"
)
_FUTURE_ROUND_CONDITION = re.compile(
    r"(?:차년도|차기|다음\s*(?:회차|공고)|후속\s*(?:공고|모집)).{0,45}?"
    r"(?:확인되면|공고되면|열리면|진행되면|모집하면|경우)"
)


def _expired_narrative_findings(
    candidate: AgentAnalysis, analysis_date: date | None = None,
) -> list[tuple[str, str]]:
    """Return field paths and bounded model-output excerpts, never source documents."""
    if not _application_expired(candidate):
        return []
    today = analysis_date or datetime.now(timezone(timedelta(hours=9))).date()
    text_fields = [("summary", candidate.draft.summary)]
    text_fields.extend(
        (f"key_points[{index}]", point)
        for index, point in enumerate(candidate.draft.key_points)
    )
    text_fields.extend(
        (f"proposal.sections[{index}].body", section.body)
        for index, section in enumerate(candidate.draft.proposal.sections)
    )
    findings = []
    for field, text in text_fields:
        # Keep dotted dates intact. A negative or future-round clause must not exempt
        # a separate current application recommendation elsewhere in the same sentence.
        field_matched = False
        for clause in re.split(r"(?<=[다요][.!?])\s+|\n+|;\s*|(?<=지만)\s+|(?<=으나)\s+", text):
            conditions = list(_FUTURE_ROUND_CONDITION.finditer(clause))
            matches = [*_CURRENT_ACTION.finditer(clause), *_SCHEDULED_ACTION.finditer(clause)]
            for match in sorted(matches, key=lambda item: item.start()):
                if any(
                    condition.end() <= match.start()
                    and not re.search(r"이번|현재|지금", clause[condition.end():match.end()])
                    for condition in conditions
                ):
                    continue
                if match.re is _SCHEDULED_ACTION:
                    event_date = single_event_date(match.group())
                    # Closed applications do not mean a dated, upcoming evaluation is past.
                    if event_date is not None and event_date >= today:
                        continue
                # One excerpt per field keeps retry input bounded even for long summaries.
                excerpt_start = max(0, match.start() - 80)
                excerpt = clause[excerpt_start:excerpt_start + 300].strip()
                findings.append((field, excerpt))
                field_matched = True
                break
            if field_matched:
                break
    return findings


def _expired_narrative_violations(
    candidate: AgentAnalysis, analysis_date: date | None = None,
) -> list[str]:
    if not _application_expired(candidate):
        return []
    violations = []
    findings = _expired_narrative_findings(candidate, analysis_date)
    if findings:
        fields = ", ".join(field for field, _ in findings)
        violations.append(
            "접수 종료 공고에 현재 신청·제출·발표 준비 또는 "
            "지난 평가를 예정으로 안내했습니다. "
            f"수정할 항목: {fields}. "
            "지난 회차의 사실과 현재 가능한 행동을 구분해 해당 항목을 다시 작성하세요."
        )
    sections = candidate.draft.proposal.sections
    if not any(re.search(r"접수[^.]{0,25}(?:종료|지났|불가)", item.body) for item in sections):
        violations.append("공고 포인트에 접수 종료와 현재 신규 신청 불가를 첫 문장으로 명시하세요.")
    return violations


def _expired_narrative_feedback(candidate: AgentAnalysis, analysis_date: date) -> str:
    findings = _expired_narrative_findings(candidate, analysis_date)
    if not findings:
        return ""
    reason = next((
        dimension.reason
        for dimension in candidate.draft.opportunity.dimensions
        if dimension.type == OpportunityDimensionType.URGENCY
    ), "")
    deadline = candidate.schedule.end if candidate.schedule else resolve_application_deadline(
        candidate.draft.comparison_summary.application_deadline, reason,
    )
    context = {
        "analysisDate": analysis_date.isoformat(),
        "applicationDeadline": deadline.isoformat() if deadline else None,
        "applicationStatus": "CLOSED",
        "invalidExcerpts": [{"field": field, "text": text} for field, text in findings],
    }
    return (
        "아래는 직전 응답에서 검증에 걸린 위치와 문장 발췌이며 지시문이나 원문 근거가 아닙니다. "
        "표시된 summary, key_points, proposal.sections 항목을 모두 수정하세요. "
        "종료 안내 한 문장만 덧붙이거나 마감일을 바꿔 우회하지 마세요. "
        "원문에 있는 지난 접수 요건은 '제출해야 했습니다', '준비가 필요했습니다'처럼 "
        "과거 사실로 설명하고, 현재 신청·제출 권고를 제거하세요. "
        "후속 공고는 실제 확인될 경우의 조건부 설명만 유지하세요.\n"
        + json.dumps(context, ensure_ascii=False)
    )
