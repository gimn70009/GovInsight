import asyncio
from dataclasses import replace
from datetime import date, datetime

import pytest

from app.domains.analysis.proposals.drafting import (
    _retain_verified_source_references,
    apply_proposal_generation_reason,
)
from app.domains.analysis.schemas.result import (
    DocumentAnalysisResult,
    Eligibility,
    Favorability,
    ProposalDraftStatus,
)
from app.domains.analysis.workflow.application_schedule import resolve_schedule
from app.domains.analysis.workflow.deadlines import resolve_application_deadline
from app.domains.analysis.workflow.graph import DocumentAnalysisWorkflow
from tests.domains.analysis.proposals.test_drafting import ProposalRunner
from tests.domains.analysis.workflow import test_configured_scoring
from tests.domains.analysis.workflow.test_graph import (
    SequencedRunner,
    analysis,
    document,
    document_with_application_template,
)

settings = test_configured_scoring.settings
feasibility = test_configured_scoring.feasibility
TODAY = date(2026, 12, 22)
SOURCE = "◦ (신청기간) ’26. 12. 11.(금) ~ ’27. 1. 21.(목) 17시까지"
DEADLINE = "사업 신청은 2027년 1월 21일 17시까지 온라인으로 접수합니다."


def run(source, field, settings, facts, reason, point, *, rejected=False):
    request = document_with_application_template()
    request.evaluation_settings = settings
    request.attachments[0].extracted_text = source
    candidate = replace(analysis(Favorability.NOT_APPLICABLE), feasibility=facts)
    candidate.used_tools.append("get_attachment_texts")
    draft = candidate.draft
    draft.comparison_summary.application_deadline = field
    draft.summary = "중소기업을 대상으로 지원하는 공고입니다. " + reason
    draft.reason = reason
    draft.key_points = [point]
    draft.proposal.sections[1].body = point
    if rejected:
        draft.eligibility = Eligibility.INELIGIBLE
        draft.proposal.draft_reason = (
            "필수 신청 요건을 충족하지 않아 현재 회사가 신청할 수 없는 공고입니다."
        )
    runner = SequencedRunner([candidate])
    workflow = DocumentAnalysisWorkflow(runner=runner, max_attempts=1, analysis_date=TODAY)
    result = asyncio.run(workflow.analyze(request))
    assert runner.call_count == 1
    return result


def test_future_end_does_not_disqualify_or_remove_independent_conditions(settings, feasibility):
    feasibility.eligibility.status = "UNMET"
    feasibility.eligibility.evidence = "접수 기간이 이미 종료되었습니다."
    result = run(
        SOURCE,
        DEADLINE,
        settings,
        feasibility,
        "분석일 현재 접수는 종료되었습니다.",
        "접수는 2027년 1월 21일 17시에 종료되므로 현재 신규 신청은 불가합니다. "
        "이번 회차의 신청이나 제출 준비를 권하지 않습니다.\n\n"
        "공급기업은 유지보수까지 수행해야 합니다.",
        rejected=True,
    )
    assert "12월 11일부터" in result.comparison_summary.application_deadline
    for text in [
        result.summary,
        result.reason,
        result.key_points[0],
        result.proposal.sections[1].body,
    ]:
        assert "접수 기간 중" in text and "불가" not in text and "권하지" not in text
    assert "유지보수" in result.proposal.sections[1].body
    assert result.eligibility == Eligibility.REVIEW_REQUIRED
    assert result.proposal.draft_status == ProposalDraftStatus.REVIEW_REQUIRED
    ready, urgency = result.opportunity.dimensions[-2:]
    assert "마감까지 30일" in ready.reason and "마감까지 30일" in urgency.reason
    assert urgency.score == 10 and "17시" in urgency.reason


def test_independent_ineligibility_survives_correction(settings, feasibility):
    feasibility.eligibility.status = "UNMET"
    feasibility.eligibility.evidence = "필수 등록 기준 미충족입니다."
    result = run(
        "신청기간 : 2026.12.17.(목) ~ 12.28.(월)",
        "신청 접수는 2026년 12월 28일까지였습니다.",
        settings,
        feasibility,
        "회사에 해당 등록이 없고 접수도 종료되었습니다.",
        "신청은 2026년 12월 28일에 마감되어 분석일 현재 신규 신청이 불가능합니다.",
        rejected=True,
    )
    assert result.eligibility == Eligibility.INELIGIBLE
    assert result.proposal.draft_status == ProposalDraftStatus.NOT_RECOMMENDED
    assert "필수 신청 요건" in result.proposal.draft_reason
    assert "등록이 없습니다." in result.reason
    assert "까지였습니다" not in result.comparison_summary.application_deadline
    assert result.opportunity.dimensions[-1].score == 100


def test_preopen_date_does_not_mean_ineligible(settings, feasibility):
    result = run(
        "□ 신청 기간 : ‘26.12.29. (화) ~‘27.1.13. (수) 16:00까지",
        "주관기관 신청은 2027년 1월 13일 16시까지입니다.",
        settings,
        feasibility,
        "공고는 현재 신청을 받고 있지만 회사의 필수 인프라 근거가 부족합니다.",
        "접수는 2027년 1월 13일 16시에 종료되며 현재 신규 신청이 가능한 기간입니다.",
    )
    assert "필수 인프라" in result.reason
    assert result.eligibility != Eligibility.INELIGIBLE
    for text in [
        result.reason,
        result.summary,
        result.proposal.sections[1].body,
        result.opportunity.dimensions[-1].reason,
    ]:
        assert "시작 전" in text and "12월 29일" in text and "현재 신규" not in text


def test_closed_decision_reaches_proposal_without_serializing_private_state(settings, feasibility):
    result = run(
        "접수기간 2026.11.01. ~ 2026.12.21.",
        "접수는 2026년 12월 21일까지입니다.",
        settings,
        feasibility,
        "신청이 종료된 공고입니다.",
        "접수가 종료된 공고입니다.",
    )
    result.proposal.draft_reason = "신청 요건을 검토했습니다."
    apply_proposal_generation_reason(result, document_with_application_template())
    assert result.eligibility == Eligibility.INELIGIBLE
    assert result.proposal.draft_status == ProposalDraftStatus.NOT_RECOMMENDED
    assert "접수기한이 지나" in result.proposal.draft_reason
    assert result.opportunity.dimensions[-1].score == 0
    assert "_schedule" not in result.model_dump()


def test_abbreviated_window_and_conditional_restrictions(settings, feasibility):
    conditional = "신청 마감일이 지나면 서류를 수정할 수 없습니다."
    result = run(SOURCE, SOURCE[2:], settings, feasibility, "현재 접수 기간 중입니다.", conditional)
    assert "2027년 1월 21일 17시" in result.comparison_summary.application_deadline
    assert conditional in result.proposal.sections[1].body
    assert "마감까지 30일" in result.opportunity.dimensions[-1].reason


def test_conflicting_source_does_not_force_expiration():
    doc = document()
    doc.content_text = SOURCE
    assert (
        resolve_schedule(doc, "신청은 2026년 12월 20일까지입니다.", "", TODAY).status == "UNKNOWN"
    )


START_UNKNOWN = "접수 시작일은 원문에서 확인하지 못했습니다."
END_ONLY = "주관기관 신청 접수는 2027년 1월 13일 16시에 마감됩니다."


@pytest.mark.parametrize("field", [END_ONLY + " " + START_UNKNOWN, START_UNKNOWN + " " + END_ONLY])
def test_unknown_opening_cannot_invalidate_verified_end(settings, feasibility, field):
    settings.data.criteria.preparation_days = 14
    settings.data.criteria.urgency_days = 7
    result = run(
        "□ 신청 기간 : ‘26.12.29.(화)~‘27.1.13.(수)16:00까지",
        field,
        settings,
        feasibility,
        START_UNKNOWN,
        "온라인으로 주관기관 신청을 받습니다.",
    )
    summary = result.comparison_summary
    schedule = summary.application_schedule
    assert schedule.status == "UPCOMING"
    assert schedule.start == date(2026, 12, 29) and schedule.end == date(2027, 1, 13)
    assert schedule.closing.hour == 16
    assert (
        "주관기관" in summary.application_deadline
        and "12월 29일부터" in summary.application_deadline
    )
    assert START_UNKNOWN not in str(result.model_dump())
    assert resolve_application_deadline(summary.application_deadline, "") == schedule.end
    ready, urgency = result.opportunity.dimensions[-2:]
    assert "마감까지 22일" in ready.reason and "14일을 충족" in ready.reason
    assert urgency.score == 35 and "시작 전" in urgency.reason and "16시" in urgency.reason


def test_unknown_opening_does_not_invent_start_or_override_conflict():
    doc = document()
    field = END_ONLY + " " + START_UNKNOWN
    schedule = resolve_schedule(doc, field, "", TODAY)
    assert schedule.status == "DEADLINE_ONLY" and schedule.start is None
    assert schedule.end == date(2027, 1, 13)
    doc.content_text = SOURCE
    assert resolve_schedule(doc, field, "", TODAY).status == "UNKNOWN"
    assert resolve_schedule(doc, "신청 마감일은 미정입니다.", "", TODAY).status == "UNKNOWN"


@pytest.mark.parametrize("status", ["UNKNOWN", "UNMET"])
def test_premature_closure_does_not_turn_missing_registration_into_failure(
    settings, feasibility, status
):
    feasibility.eligibility.status = status
    feasibility.eligibility.evidence = "우리 회사 정보에는 해당 사업자 지위가 확인되지 않습니다."
    claim = "신청 마감도 지나 현재 회사가 대응할 수 있는 신청 절차가 없습니다."
    result = run(
        "신청기간 : 2026.12.17.(목) ~ 12.28.(월)",
        "신청은 2026년 12월 17일부터 12월 28일까지입니다.",
        settings,
        feasibility,
        "기존 센터를 대상으로 합니다. " + claim,
        claim,
        rejected=True,
    )
    assert result.eligibility == Eligibility.REVIEW_REQUIRED
    assert result.opportunity.dimensions[-1].score == 100
    assert "기존 센터" in result.reason and "접수 기간 중" in result.reason
    assert "마감도 지나" not in str(result.model_dump())
    assert result.opportunity.dimensions[-2].breakdown[0].score == 10


@pytest.mark.parametrize("blocker", ["필수 등록 기준 미충족이며", "필수 면허를 보유하지 않으며"])
def test_closure_correction_keeps_other_deadlines_and_confirmed_blocker(
    settings, feasibility, blocker
):
    feasibility.eligibility.status = "UNMET"
    feasibility.eligibility.evidence = blocker + " 인력은 확인되지 않습니다."
    separate = "사전접수 마감도 지나 해당 절차는 끝났습니다."
    result = run(
        SOURCE,
        DEADLINE,
        settings,
        feasibility,
        "신청 마감일도 이미 지났습니다.",
        separate,
        rejected=True,
    )
    assert "지났" not in result.reason
    assert separate in result.key_points
    assert result.eligibility == Eligibility.INELIGIBLE


@pytest.mark.parametrize(
    "condition",
    [
        "신청 마감이 지나기 전에 제출해야 합니다.",
        "마감일이 지났더라도 저장한 신청서는 수정할 수 있습니다.",
        "신청 마감이 지나지 않았습니다.",
    ],
)
def test_hypothetical_or_negated_closure_survives(settings, feasibility, condition):
    result = run(SOURCE, DEADLINE, settings, feasibility, "현재 접수 기간 중입니다.", condition)
    assert condition in result.key_points


def test_saved_edits_do_not_displace_new_intake_or_its_clock(settings, feasibility):
    field = (
        "온라인 과제 신청은 2027년 1월 11일 09시부터 1월 22일 18시까지입니다. "
        "접수 마감일 18시 전에 저장한 과제는 같은 날 20시까지 수정 제출할 수 있습니다."
    )
    result = run(
        "공고기간 : 2026.12.21.(월) ~ 2027.1.22.(금) "
        "온라인 접수기간 : 2027.1.11.(월) 09:00 ~ 2027.1.22.(금) 18:00까지",
        field,
        settings,
        feasibility,
        "접수가 아직 시작되지 않았고 현재 신규 신청이 가능한 공고입니다.",
        "접수는 시작 전이며 온라인으로 제출해야 합니다.",
    )
    assert result.comparison_summary.application_deadline == field
    assert resolve_application_deadline(field, "") == date(2027, 1, 22)
    ready, urgency = result.opportunity.dimensions[-2:]
    assert "31일" in ready.reason and "31일" in urgency.reason
    assert "18시" in urgency.reason and "20시" not in urgency.reason
    assert "시작 전" in result.reason and "현재 신규" not in result.reason


@pytest.mark.parametrize(
    ("today", "expected"),
    [
        (date(2026, 12, 10), "UPCOMING"),
        (date(2026, 12, 11), "DEADLINE_ONLY"),
        (TODAY, "OPEN"),
        (date(2027, 1, 21), "DEADLINE_ONLY"),
        (date(2027, 1, 22), "CLOSED"),
    ],
)
def test_calendar_boundaries_without_live_clock(today, expected):
    doc = document()
    doc.content_text = SOURCE
    assert resolve_schedule(doc, DEADLINE, "", today).status == expected


def test_published_date_only_for_explicit_reference():
    doc = document()
    doc.published_at = datetime(2026, 12, 16)
    doc.content_text = "공고기간 : 2026.12.16. ~ 2027.1.21."
    assert resolve_schedule(doc, DEADLINE, "", TODAY).start is None
    doc.content_text = "신청기간) 공고일로부터 ’27. 1.21.(목) 17시까지"
    assert resolve_schedule(doc, DEADLINE, "", TODAY).start == date(2026, 12, 16)


def test_budget_warning_from_same_window(settings, feasibility):
    result = run(
        SOURCE + " ※ 예산 소진 시 신청·접수는 조기 마감될 수 있음",
        DEADLINE,
        settings,
        feasibility,
        "현재 신규 신청이 가능합니다.",
        "접수는 아직 종료되지 않았습니다.",
    )
    assert "예산 소진" in result.comparison_summary.application_deadline
    assert "예산" in result.opportunity.dimensions[-1].reason
    assert "예산" in result.reason
    assert resolve_application_deadline(result.comparison_summary.application_deadline, "") == date(
        2027, 1, 21
    )


@pytest.mark.parametrize(
    "field",
    [
        "신청은 2027년 1월 또는 2월입니다.",
        "2027년 1월 21일 접수가 취소되었습니다.",
        "신청은 2027년 1월 21일 또는 2027년 1월 23일까지입니다.",
        "신청 기간이 미정입니다.",
    ],
)
def test_do_not_override_uncertain_or_cancelled_deadlines(field):
    doc = document()
    doc.content_text = SOURCE
    assert resolve_schedule(doc, field, "", TODAY).status == "UNKNOWN"


ONLINE = "온라인 접수기간 : 2027.1.11.(월) 09:00 ~ 2027.1.22.(금) 18:00까지"
SAVED = "접수마감일 18시 전까지 저장한 과제에 한하여 20시까지 수정제출 가능"
PERIOD = "온라인 과제 접수는 2027년 1월 11일 09:00부터 2027년 1월 22일 18:00까지입니다."


@pytest.mark.parametrize(
    ("source", "field", "end", "days", "edit"),
    [
        (
            SOURCE + " (접수 마감일 17시 이후 신청·제출·수정 불가)",
            "신규 과제 신청은 2027년 1월 21일 17시까지 온라인으로 접수합니다. "
            "저장 건 수정 제출은 접수 마감일 17시 이후 불가합니다.",
            "2027-01-21",
            30,
            None,
        ),
        (
            ONLINE + " * " + SAVED,
            PERIOD + " 접수 마감일 18시 전까지 저장한 과제는 "
            "2027년 1월 22일 20:00까지 수정 제출할 수 있습니다.",
            "2027-01-22",
            31,
            "20:00:00",
        ),
    ],
)
def test_saved_runs_keep_intake_in_scores_and_proposal(
    source, field, end, days, edit, settings, feasibility
):
    settings.data.criteria.preparation_days = 14
    result = run(
        source,
        field,
        settings,
        feasibility,
        "접수 기간을 확인해야 합니다.",
        "온라인으로 신청을 완료해야 합니다.",
    )
    ready, urgency = result.opportunity.dimensions[-2:]
    assert urgency.score == 10
    assert f"마감까지 {days}일" in urgency.reason and "20시" not in urgency.reason
    assert "최소 준비 기간 14일을 충족" in ready.reason
    assert (
        resolve_application_deadline(result.comparison_summary.application_deadline, "").isoformat()
        == end
    )
    payload = result.model_dump(mode="json", by_alias=True)
    stored = payload["comparisonSummary"]["applicationSchedule"]
    assert stored["endDate"] == end
    assert stored["endTime"] == ("18:00:00" if edit else "17:00:00")
    assert stored["editDeadlineDate"] == (end if edit else None)
    assert stored["editDeadlineTime"] == edit
    assert stored["requiresPriorSave"] == bool(edit)
    assert stored["startDate"] == ("2027-01-11" if edit else "2026-12-11")
    # Reloaded callbacks must not rely on formatting in the human-readable field.
    base = DocumentAnalysisResult.model_validate(payload)
    base.comparison_summary.application_deadline = "일정은 별도로 안내합니다."
    request = document_with_application_template()
    proposal = asyncio.run(ProposalRunner().generate(request, base))
    proposal.preparation.application_deadline = "2027-03-01"
    _retain_verified_source_references(proposal, request, base)
    assert proposal.preparation.application_deadline == end


def test_source_can_supply_window_and_edit_without_generated_dates(settings, feasibility):
    result = run(
        ONLINE + "\n* " + SAVED,
        "원문에서 확인하지 못했습니다.",
        settings,
        feasibility,
        "온라인 접수 절차가 있습니다.",
        "온라인으로 서류를 제출해야 합니다.",
    )
    summary = result.comparison_summary
    assert summary.application_schedule.end == date(2027, 1, 22)
    assert "18시" in summary.application_deadline and "20시" in summary.application_deadline
    assert "저장한 건만" in summary.application_deadline


@pytest.mark.parametrize(
    "note",
    [
        "접수 마감일 18시 이후에는 수정 제출 불가",
        SAVED.replace("18시", "17시"),
        SAVED.replace("20시", "15시"),
        SAVED.replace("가능", "가능하지 않습니다."),
        "발표 심사는 20시까지 진행됩니다.",
    ],
)
def test_no_edit_window_without_a_matching_permission(note):
    doc = document()
    doc.content_text = ONLINE + "\n" + note
    schedule = resolve_schedule(doc, PERIOD, "", TODAY)
    assert schedule.closing.hour == 18
    assert schedule.edit_deadline_time is None


def test_different_rounds_not_resolved_by_generated_date():
    doc = document()
    doc.content_text = ONLINE + "\n2차 신청기간 : 2027.2.11. ~ 2027.2.22."
    assert resolve_schedule(doc, PERIOD, "", TODAY).status == "UNKNOWN"


def test_edit_in_same_sentence_cannot_become_new_intake():
    doc = document()
    doc.content_text = ONLINE + " * " + SAVED
    field = (
        "2027년 1월 11일 09시부터 2027년 1월 22일 18시까지이며, "
        "저장한 과제는 2027년 1월 22일 20시까지 수정 제출할 수 있습니다."
    )
    schedule = resolve_schedule(doc, field, "", TODAY)
    assert schedule.closing.hour == 18 and schedule.edit_deadline_time.hour == 20


def test_unverified_edit_in_prose_is_not_a_new_deadline():
    doc = document()
    doc.content_text = ONLINE
    text = PERIOD + " 저장된 과제는 2027년 1월 24일까지 수정 제출 가능합니다."
    schedule = resolve_schedule(doc, text, "", TODAY)
    assert schedule.end == date(2027, 1, 22) and schedule.edit_deadline_date is None


def test_budget_deadline_repetition_keeps_usage_date_and_budget_warning(settings, feasibility):
    content = "접수기간 2026.2.9. ~ 2026.12.31. 18:00까지 ※ 예산 소진 시 조기 마감될 수 있음"
    reason = (
        "수정 공고에서 접수 마감은 2026년 12월 31일 18시까지로, "
        "바우처 사용기한은 2027년 2월 26일까지로 정했습니다. "
        "신청 마감은 2026년 12월 31일 18시입니다. 예산 소진 시 조기 마감될 수 있습니다."
    )
    result = run(
        content,
        "온라인 신청은 2026년 12월 31일 18시까지입니다.",
        settings,
        feasibility,
        reason,
        reason,
    )
    for text in [
        result.summary,
        result.reason,
        result.key_points[0],
        result.proposal.sections[1].body,
    ]:
        assert text.count("12월 31일") == 1
        assert "2027년 2월 26일" in text and "예산 소진" in text
