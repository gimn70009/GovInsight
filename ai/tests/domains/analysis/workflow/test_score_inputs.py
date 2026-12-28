import asyncio
from dataclasses import replace
from datetime import date, time

import pytest
from openai import pydantic_function_tool

from app.domains.analysis.schemas.feasibility import NoticeFacts
from app.domains.analysis.schemas.result import Favorability
from app.domains.analysis.workflow.agent import ConfiguredBaseAnalysisDraft
from app.domains.analysis.workflow.application_schedule import resolve_schedule
from app.domains.analysis.workflow.configured_scoring import finalize_configured_score
from app.domains.analysis.workflow.graph import DocumentAnalysisWorkflow
from app.domains.analysis.workflow.score_inputs import score_preparation
from app.domains.analysis.workflow.scoring_evidence import stabilize_scoring
from tests.domains.analysis.proposals.test_drafting import ProposalRunner
from tests.domains.analysis.workflow import test_configured_scoring as scoring
from tests.domains.analysis.workflow.test_application_schedule import TODAY
from tests.domains.analysis.workflow.test_graph import SequencedRunner, analysis, document
from tests.domains.analysis.workflow.test_scoring_evidence import repeat as repeat_fixture

settings = scoring.settings
feasibility = scoring.feasibility
repeat = repeat_fixture


def notice(**values):
    return NoticeFacts.model_validate(dict(
        action="APPLICATION", dates=[], task_scope="WORK", benefit_for="APPLICANT",
        outcome_for="APPLICANT", partnership="NOT_STATED", partner_quote="",
        preparation="NONE", preparation_quote="",
    ) | values)


def direct(choice, quote):
    return dict(selected=choice, quote=quote, status="DIRECT", focus="")


def test_schema_requests_notice_facts_without_generated_urgency():
    schema = pydantic_function_tool(ConfiguredBaseAnalysisDraft)["function"]["parameters"]
    response = schema["$defs"]["ScoringResponse"]
    assert "notice" in response["required"]
    assert "urgency" not in response["properties"]
    assert "score" not in schema["$defs"]["NoticeFacts"]["properties"]


@pytest.mark.parametrize(("body", "deadline", "expected", "urgency"), [
    (
        "접수기간 : 2026.12.21.(월) ~ 2027.1.25.(월)까지 (한국표준시)",
        "국내기관은 2027년 1월 25일까지 온라인 접수합니다. "
        "해외기관은 2027년 1월 25일까지 이메일 접수합니다.",
        date(2027, 1, 25), 10,
    ),
    (
        "신청기간 : 2026.12.17.(목) ~ 12.28.(월)",
        "사업자 지정 신청은 2026년 12월 28일까지 접수합니다. "
        "접수 시작 시각과 마감 시각은 원문에서 확인하지 못했습니다.",
        date(2026, 12, 28), 100,
    ),
])
def test_scoring_reconciles_source_and_protects_existing_fields(
    settings, feasibility, body, deadline, expected, urgency
):
    settings.data.criteria.urgency_days = 7
    doc = document()
    doc.evaluation_settings = settings
    doc.content_text = body
    candidate = replace(analysis(Favorability.NOT_APPLICABLE), feasibility=feasibility)
    summary = candidate.draft.comparison_summary
    summary.application_deadline = deadline
    summary.eligibility = "직전 연도 매출 요건은 별도로 검토해야 합니다."
    eligibility = candidate.draft.eligibility
    runner = SequencedRunner([candidate])
    wf = DocumentAnalysisWorkflow(runner=runner, max_attempts=1, analysis_date=TODAY)
    result = asyncio.run(wf.analyze(doc))
    assert runner.call_count == 1
    assert result.eligibility == eligibility
    assert result.comparison_summary.eligibility == "직전 연도 매출 요건은 별도로 검토해야 합니다."
    assert result.comparison_summary.application_schedule.end == expected
    ready, timing = result.opportunity.dimensions[-2:]
    assert timing.score == urgency
    assert f"마감까지 {(expected - TODAY).days}일" in timing.reason
    assert "기한이 불분명" not in ready.reason


@pytest.mark.parametrize("field", [
    "신청은 2027년 1월 8일까지입니다. 별도 접수는 2027년 1월 9일까지입니다.",
    "신청은 2027년 1월 8일부터입니다.",
    "접수 기간은 2027년 1월 8일까지로 변경될 수 있습니다.",
])
def test_unresolved_conflict_cannot_be_forced_by_a_date_or_model(settings, field):
    doc = document()
    doc.evaluation_settings = settings
    doc.content_text = "접수기간 2026.12.1 ~ 2027.1.8"
    assert not resolve_schedule(doc, field, "", TODAY, scoring=True).end


def test_only_source_backed_dates_for_this_step_apply():
    doc = document()
    doc.content_text = (
        "이의신청은 2026년 12월 31일까지 가능합니다.\n"
        "기관 승인은 2027년 1월 3일까지입니다."
    )
    events = [
        dict(step="APPEAL", quote="이의신청은 2026년 12월 31일까지 가능합니다."),
        dict(step="APPROVAL", quote="기관 승인은 2027년 1월 3일까지입니다."),
        dict(step="APPEAL", quote="이의신청은 2027년 1월 7일까지입니다."),
    ]
    facts = notice(action="APPEAL", dates=events)
    schedule = resolve_schedule(doc, "", "", TODAY, scoring=True, notice=facts)
    assert schedule.end == date(2026, 12, 31)
    facts.action = "APPLICATION"
    assert not resolve_schedule(doc, "", "", TODAY, scoring=True, notice=facts).end


def test_quoted_appeal_preserves_time_and_ignores_approval():
    doc = document()
    appeal = "이의신청 기한은 2027년 1월 8일 16:00까지입니다."
    approval = "기관 승인 기한은 2027년 1월 9일 18시까지입니다."
    doc.content_text = appeal + "\n" + approval
    details = notice(action="APPEAL", dates=[
        dict(step="APPEAL", quote=appeal), dict(step="APPROVAL", quote=approval),
    ])
    schedule = resolve_schedule(doc, "", "", TODAY, scoring=True, notice=details)
    assert schedule.end == date(2027, 1, 8) and schedule.closing == time(16)


def test_verified_intake_is_separate_from_the_preliminary_deadline():
    doc = document()
    early = "사전수요 제출은 2027년 1월 4일부터 1월 8일 15시까지입니다."
    main = "본 신청은 2027년 1월 18일부터 1월 22일 15시까지입니다."
    doc.content_text = early + "\n" + main
    facts = notice(dates=[
        dict(step="PRELIMINARY", quote=early), dict(step="APPLICATION", quote=main),
    ])
    sc = resolve_schedule(doc, early + " " + main, "", TODAY, scoring=True, notice=facts)
    assert sc.end == date(2027, 1, 22) and sc.closing == time(15)


@pytest.mark.parametrize("scope", ["QUALIFICATION", "BACKGROUND", "OTHER"])
def test_task_evidence_must_be_for_this_applicant_even_with_keyword_hit(
    settings, feasibility, scope
):
    settings.data.criteria.tasks = ["데이터 분석"]
    quote = "수행 과업: 데이터 분석"
    fit, _ = scoring.preference_scores(
        settings, feasibility, quote, task=direct("데이터 분석", quote),
        notice=notice(task_scope=scope),
    )
    assert fit["breakdown"][1]["score"] == 0


def test_other_party_cannot_gain_value_from_an_identical_search_hit(settings, feasibility):
    settings.data.criteria.business_types = ["판로·수출"]
    settings.data.criteria.goals = ["신규 고객 확보"]
    quote = "지원 내용: 해외 판로개척 지원 및 바이어 매칭"
    _, value = scoring.preference_scores(
        settings, feasibility, quote,
        business_type=direct("판로·수출", quote), goal=direct("신규 고객 확보", quote),
        notice=notice(benefit_for="OTHER", outcome_for="OTHER"),
    )
    assert value["score"] == 0


def test_duplicate_scope_check_preserves_independent_positive_source(settings, feasibility):
    settings.data.criteria.tasks = ["데이터 분석"]
    quote = "제안 자격은 데이터 분석에 관심이 있는 기업입니다."
    fit, _ = scoring.preference_scores(
        settings, feasibility, quote + "\n수요조사 대상 기술: 데이터 분석",
        title="기술 수요조사", task=direct("데이터 분석", quote),
        notice=notice(action="SURVEY", task_scope="QUALIFICATION"),
    )
    assert fit["breakdown"][1]["score"] == 40


@pytest.mark.parametrize("claim", [
    "타 기관과 컨소시엄을 구성해 신청할 수 있으나 필수는 아닙니다.",
    "협력기관과 함께 참여해도 됩니다.",
    "파트너가 확보됐는지 확인되지 않습니다.",
])
def test_optional_partner_decision_does_not_parse_model_sentences(feasibility, claim):
    quote = "타 기관과 협력(컨소시엄)하여 사업 신청 가능"
    context = notice(partnership="OPTIONAL", partner_quote=quote)
    prep = feasibility.prerequisites
    prep.status = prep.partner = "UNKNOWN"
    prep.evidence = claim
    scored = score_preparation(feasibility, prep, context, [quote])
    assert scored.prerequisites.status == "CONFIRMED"
    assert scored.prerequisites.partner == "NOT_REQUIRED"
    assert prep.status == prep.partner == "UNKNOWN"
    with_docs = score_preparation(feasibility, prep, context, [quote, "사업계획서 제출 필수"])
    assert with_docs.prerequisites.status == "UNKNOWN"
    assert "사업계획서" in with_docs.prerequisites.evidence
    required = score_preparation(feasibility, prep, context, [quote, "단독 신청 불가"])
    assert required.prerequisites.partner == "UNKNOWN"


def test_missing_partner_or_document_quote_cannot_clear_requirement(feasibility):
    prep = feasibility.prerequisites
    prep.status = prep.partner = "UNKNOWN"
    missing = notice(partnership="OPTIONAL", partner_quote="다른 기관과 협력하여 신청 가능")
    result = score_preparation(feasibility, prep, missing, ["공고 원문입니다."])
    assert result.prerequisites.partner == result.prerequisites.status == "UNKNOWN"


@pytest.mark.parametrize(("quote", "choice"), [
    ("SS 시스템 인건비 지급액에 맞춰 인건비 계상률 입력 필요", "인력·채용"),
    ("직무교육과 현장멘토링 운영을 위해 실습기관에 참여학생 1인당 월 10만원 지원", "교육·훈련"),
])
def test_payroll_and_teaching_students_are_not_employer_benefits(
    settings, feasibility, quote, choice
):
    settings.data.criteria.business_types = [choice]
    _, value = scoring.preference_scores(
        settings, feasibility, quote, business_type=direct(choice, quote),
    )
    assert value["breakdown"][0]["score"] == 0


def test_construction_and_market_access_do_not_assume_other_benefits(settings, feasibility):
    settings.data.criteria.tasks = ["기술 사업화"]
    settings.data.criteria.business_types = ["실증·검증"]
    market = "중소기업의 글로벌시장 진출 활성화를 위한 공고입니다."
    factory = "신규 설비 구축을 위한 제조데이터 수집 기반 구축 지원"
    fit, value = scoring.preference_scores(
        settings, feasibility, market + "\n" + factory,
        task=direct("기술 사업화", market), business_type=direct("실증·검증", factory),
    )
    assert fit["breakdown"][1]["score"] == value["breakdown"][0]["score"] == 0


def test_scoring_does_not_edit_submission_documents_or_eligibility(repeat):
    doc, model, _ = repeat
    doc.scoring_evidence = None
    model.notice = notice(action="NONE")
    _, saved = stabilize_scoring(doc, model)
    candidate = analysis(Favorability.NOT_APPLICABLE)
    draft = candidate.draft
    draft.opportunity.scoring_evidence = saved
    draft.proposal.preparation = asyncio.run(ProposalRunner().generate(doc, None)).preparation
    original = draft.model_copy(deep=True)
    wf = DocumentAnalysisWorkflow(runner=SequencedRunner([]), max_attempts=1, analysis_date=TODAY)
    result = wf._finalize_node({
        "document": doc,
        "candidate": replace(candidate, feasibility=model.feasibility,
                             score_preparation=model.feasibility.prerequisites),
    })["result"]
    before, after = original.proposal.preparation, result.proposal.preparation
    assert after.eligibility_checklist == before.eligibility_checklist
    assert after.submission_documents == before.submission_documents
    assert result.comparison_summary.eligibility == original.comparison_summary.eligibility
    assert result.eligibility == original.eligibility
    assert result.opportunity.dimensions[-1].score == 0
    assert "신청 기한이 불분명" not in result.opportunity.dimensions[-2].reason


def test_source_facts_survive_repeat_while_new_settings_change_urgency(repeat):
    doc, model, other = repeat
    doc.scoring_evidence = None
    model.notice = notice(action="SURVEY")
    _, saved = stabilize_scoring(doc, model)
    doc.scoring_evidence = saved.model_dump(mode="json")
    other.notice = notice(action="NONE")
    restored, _ = stabilize_scoring(doc, other)
    assert restored.notice.action == "SURVEY"
    opportunity = analysis(Favorability.NOT_APPLICABLE).draft.opportunity
    opportunity.scoring_evidence = saved
    opportunity.dimensions[-1].reason = "회사 행동 없음으로 판단했습니다."
    for window, expected in ((7, 65), (14, 100)):
        doc.evaluation_settings.data.criteria.urgency_days = window
        result = finalize_configured_score(
            opportunity, doc.evaluation_settings, "2027년 1월 1일까지 접수합니다.", TODAY,
        )
        timing = result.dimensions[-1]
        assert timing.score == expected
        assert "수요조사 제출 기한" in timing.reason
    changed, _ = stabilize_scoring(doc, other)
    assert changed.notice.action == "NONE"
