import json
from datetime import date, timedelta
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.domains.analysis.context.company_profile import BISTELLIGENCE_PROFILE
from app.domains.analysis.context.evaluation_settings import (
    EvaluationSettingsSnapshot,
    RegisteredCertification,
    profile_for_settings,
)
from app.domains.analysis.schemas.feasibility import ProfileCheck
from app.domains.analysis.schemas.request import AnalysisJobRequest
from app.domains.analysis.schemas.result import (
    Eligibility,
    Favorability,
    OpportunityAssessment,
    OpportunityDimension,
    OpportunityDimensionType,
)
from app.domains.analysis.workflow.agent import SYSTEM_PROMPT
from app.domains.analysis.workflow.configured_scoring import (
    configured_system_prompt,
    criteria_context,
    finalize_configured_score,
)
from app.domains.analysis.workflow.profile_checks import apply_profile_checks
from tests.domains.analysis.workflow.test_graph import analysis, document


@pytest.fixture
def settings():
    root = Path(__file__).resolve().parents[5]
    data = json.loads(
        (root / "backend/src/main/resources/opportunity-settings-defaults.json").read_text(
            encoding="utf-8"
        )
    )
    return EvaluationSettingsSnapshot.model_validate({"revision": 3, "data": data})


def test_unsaved_defaults_roundtrip_to_every_document_and_new_scoring(settings):
    payload = {
        "runId": 1,
        "evaluationSettings": {
            "revision": 0,
            "data": settings.data.model_dump(mode="json", by_alias=True),
        },
        "documents": [document().model_dump(mode="json", by_alias=True)],
    }
    job = AnalysisJobRequest.model_validate_json(json.dumps(payload))
    snapshot = job.documents[0].evaluation_settings
    assert snapshot is not None
    assert snapshot.revision == 0
    assert snapshot.data.criteria.preparation_days == 14
    assert snapshot.data.criteria.urgency_days == 7
    assert profile_for_settings(snapshot).company_name == settings.data.company.name
    assert "opportunity.feasibility" in configured_system_prompt(SYSTEM_PROMPT, snapshot)
    result = finalize_configured_score(
        assessment(score=95),
        snapshot,
        "2026-12-03",
        date(2026, 11, 26),
        eligibility="INELIGIBLE",
    )
    assert result.settings_revision == 0
    assert result.scoring_policy_version == 19
    assert next(d.score for d in result.dimensions if d.type == "FEASIBILITY") <= 20
    assert next(d.score for d in result.dimensions if d.type == "URGENCY") == 100
    assert "7일 부족" in next(d.reason for d in result.dimensions if d.type == "FEASIBILITY")


@pytest.mark.parametrize("days", [None, 1, 3, 10, 18, 21, 365])
def test_custom_preparation_days_survive_job_roundtrip_and_model_context(settings, days):
    payload = settings.model_dump(mode="json", by_alias=True)
    payload["data"]["criteria"]["preparationDays"] = days
    snapshot = EvaluationSettingsSnapshot.model_validate(payload)
    job = AnalysisJobRequest(run_id=1, documents=[document()], evaluation_settings=snapshot)
    restored = AnalysisJobRequest.model_validate_json(job.model_dump_json(by_alias=True))
    applied = restored.documents[0].evaluation_settings
    assert applied.data.criteria.preparation_days == days
    context = json.loads(criteria_context(applied).split("\n", 1)[1])
    assert context["preparationDays"] == days


@pytest.mark.parametrize("days", [0, -1, 366, 1.5, True, "10", "abc"])
def test_invalid_preparation_days_are_rejected_before_analysis(settings, days):
    payload = settings.model_dump(mode="json", by_alias=True)
    payload["data"]["criteria"]["preparationDays"] = days
    with pytest.raises(ValidationError, match="preparationDays"):
        EvaluationSettingsSnapshot.model_validate(payload)


@pytest.mark.parametrize("window", [1, 3, 7, 10, 14, 18, 30, 365])
def test_custom_urgency_windows_survive_job_and_score_every_boundary(settings, window):
    payload = settings.model_dump(mode="json", by_alias=True)
    payload["data"]["criteria"]["urgencyDays"] = window
    snapshot = EvaluationSettingsSnapshot.model_validate(payload)
    job = AnalysisJobRequest(run_id=1, documents=[document()], evaluation_settings=snapshot)
    restored = AnalysisJobRequest.model_validate_json(job.model_dump_json(by_alias=True))
    applied = restored.documents[0].evaluation_settings
    assert json.loads(criteria_context(applied).split("\n", 1)[1])["urgencyDays"] == window
    today = date(2026, 10, 19)
    for remaining, expected in [
        (-1, 0),
        (0, 100),
        (window, 100),
        (window + 1, 65),
        (window * 2, 65),
        (window * 2 + 1, 35),
        (window * 4, 35),
        (window * 4 + 1, 10),
    ]:
        deadline = (today + timedelta(days=remaining)).isoformat()
        result = finalize_configured_score(assessment(), applied, deadline, today)
        assert result.dimensions[-1].score == expected


@pytest.mark.parametrize("days", [None, 0, -1, 366, 1.5, True, "10", "abc"])
def test_invalid_urgency_days_are_rejected_before_analysis(settings, days):
    payload = settings.model_dump(mode="json", by_alias=True)
    payload["data"]["criteria"]["urgencyDays"] = days
    with pytest.raises(ValidationError, match="urgencyDays"):
        EvaluationSettingsSnapshot.model_validate(payload)


def assessment(reason="신청 마감일의 확인이 필요한 사업입니다.", score=10):
    return OpportunityAssessment(
        dimensions=[
            OpportunityDimension(type=kind, score=score, reason=reason)
            for kind in OpportunityDimensionType
        ]
    )


def test_registered_company_replaces_legacy_context_and_preferences_are_not_facts(settings):
    company = settings.data.company
    company.name = "등록한 회사"
    company.projects = []
    company.certifications = []
    company.technologies = ["센서 설계"]
    settings.data.criteria.tasks = ["진출 희망 기술"]
    profile = profile_for_settings(settings)
    assert profile.company_name == "등록한 회사"
    assert profile.technologies == ("센서 설계",)
    assert "진출 희망 기술" not in str(profile)
    assert not profile.case_studies
    assert any("미등록" in value for value in profile.unknown_fields)
    assert profile_for_settings(None) is BISTELLIGENCE_PROFILE


def test_project_status_does_not_turn_plans_into_completed_evidence(settings):
    payload = settings.model_dump(by_alias=True)
    payload["data"]["company"]["projects"] = [
        {"title": "완료 과제", "description": "공개 수행 사례", "status": "COMPLETED"},
        {"title": "진행 과제", "description": "현재 개발 중", "status": "IN_PROGRESS"},
        {"title": "계획 과제", "description": "아직 시작 전", "status": "PLANNED"},
    ]
    profile = profile_for_settings(EvaluationSettingsSnapshot.model_validate(payload))
    assert len(profile.case_studies) == 1
    assert "완료 과제" in profile.case_studies[0]
    assert all("과제" not in case or "완료 과제" in case for case in profile.case_studies)
    assert sum("완료 실적 아님" in fact for fact in profile.verified_facts) == 2


def test_job_snapshot_is_authoritative_for_every_document(settings):
    job = AnalysisJobRequest(
        run_id=1, documents=[document(), document()], evaluation_settings=settings
    )
    assert all(item.evaluation_settings.revision == 3 for item in job.documents)
    encoded = job.model_dump(mode="json", by_alias=True)
    assert encoded["evaluationSettings"]["revision"] == 3
    assert AnalysisJobRequest.model_validate(encoded).documents[0].evaluation_settings == settings


def test_custom_rubric_replaces_manufacturing_requirement_without_changing_legacy(settings):
    prompt = configured_system_prompt(SYSTEM_PROMPT, settings)
    assert "사용자 설정 기회 점수 산정표" in prompt
    assert "특정 제조 AI 기술을 일률적으로 요구하지 않으며" in prompt
    assert "관심 산업과 직접 일치 40" in prompt
    assert "선택 항목의 개수" in prompt
    assert "사용자 평가 기준 데이터" in criteria_context(settings)
    assert configured_system_prompt(SYSTEM_PROMPT, None) == SYSTEM_PROMPT


def test_business_value_prompt_has_two_components_without_specificity_adjustments(settings):
    prompt = configured_system_prompt(SYSTEM_PROMPT, settings)
    business_value = prompt.split("2. BUSINESS_VALUE", 1)[1].split("3. FEASIBILITY", 1)[0]

    assert "선호 사업 유형과 직접 일치 30/인접 지원 방식\n15/무관 0" in business_value
    assert "직접 수혜 근거 70/간접 기여 근거 30/없음 0" in business_value
    assert "구체적 25" not in business_value
    assert "직접 경제가치" not in business_value
    assert "공고에 명시된 지원·계약·결과물을 근거로 판단" in business_value
    assert "금액·범위의 명시 여부를 별도 점수로 가감하지 않습니다" in business_value
    assert "미확인이어도 직접 수혜 근거가 있으면 직접 수혜 점수를 유지" in business_value
    assert "행사·홍보·네트워킹 가능성만 있으면 최대 40점" in business_value
    assert "지원 규모나 후속 계약을 추측하지" in business_value


@pytest.mark.parametrize(
    "remaining, expected",
    [(-1, 0), (0, 100), (7, 100), (8, 65), (14, 65), (15, 35), (28, 35), (29, 10)],
)
def test_deadline_buckets_are_deterministic_and_do_not_mutate_draft(settings, remaining, expected):
    today = date(2026, 10, 19)
    deadline = (today + timedelta(days=remaining)).isoformat()
    original = assessment()
    result = finalize_configured_score(original, settings, deadline, today)
    assert result.dimensions[-1].score == expected
    assert result.model_dump(by_alias=True)["settingsRevision"] == 3
    assert original.dimensions[-1].score == 10
    assert original.settings_revision == 0


@pytest.mark.parametrize(
    "score, reason",
    [
        (10, "신청 마감일이 원문에서 확인되지 않습니다."),
        (70, "상시 접수이며 예산 소진 시 마감됩니다."),
    ],
)
def test_unknown_and_rolling_deadlines_keep_validated_policy(settings, score, reason):
    result = finalize_configured_score(
        assessment(reason, score), settings, "확인 필요", date.today()
    )
    assert result.dimensions[-1].score == score


def test_no_company_action_never_gets_urgency_from_nearby_date(settings):
    result = finalize_configured_score(
        assessment("회사 행동 없음: 단순 결과 안내 게시글입니다.", 100),
        settings,
        "2026-10-20",
        date(2026, 10, 19),
    )
    assert result.dimensions[-1].score == 0


def test_finalization_and_evidence_use_same_registered_snapshot(settings):
    from app.domains.analysis.evidence.tools import AnalysisToolContext
    from app.domains.analysis.schemas.result import Favorability
    from app.domains.analysis.workflow.graph import DocumentAnalysisWorkflow
    from tests.domains.analysis.workflow.test_graph import SequencedRunner, analysis

    doc = document().model_copy(update={"evaluation_settings": settings})
    settings.data.company.name = "새 등록 회사"
    context = AnalysisToolContext(doc, 1000)
    assert context.company_profile.company_name == "새 등록 회사"
    candidate = analysis(Favorability.NOT_APPLICABLE)
    workflow = DocumentAnalysisWorkflow(runner=SequencedRunner([]), max_attempts=1)
    result = workflow._finalize_node({"document": doc, "candidate": candidate})["result"]
    assert result.opportunity.settings_revision == settings.revision


def test_urgency_explanation_stays_within_callback_length_limit(settings):
    result = finalize_configured_score(
        assessment("설명" * 250), settings, "2026-10-20", date(2026, 10, 19)
    )
    assert len(result.dimensions[-1].reason) <= 500
    assert result.dimensions[-1].score == 100


@pytest.mark.parametrize("today, days, score", [
    (date(2026, 12, 21), 35, 10),
    (date(2027, 1, 20), 5, 100),
])
def test_portal_submission_date_drives_urgency_and_preparation(settings, today, days, score):
    import asyncio

    from app.domains.analysis.schemas.result import Favorability, ProposalDocumentType
    from app.domains.analysis.workflow.graph import DocumentAnalysisWorkflow
    from tests.domains.analysis.workflow.test_graph import SequencedRunner, analysis

    field = (
        "국내기관은 2027년 1월 25일까지 한국표준시 기준으로 "
        "K-PASS에 국문 수요조사서를 제출합니다."
    )
    settings.data.criteria.preparation_days = 14
    settings.data.criteria.urgency_days = 7
    candidate = analysis(Favorability.NOT_APPLICABLE)
    candidate.draft.proposal.document_type = ProposalDocumentType.GENERAL_NOTICE
    candidate.draft.comparison_summary.application_deadline = field
    runner = SequencedRunner([candidate])
    result = asyncio.run(DocumentAnalysisWorkflow(
        runner=runner, max_attempts=1, analysis_date=today,
    ).analyze(document().model_copy(update={
        "evaluation_settings": settings, "content_text": field,
    })))
    assert runner.call_count == 1
    assert result.comparison_summary.application_deadline == field
    ready, urgency = result.opportunity.dimensions[-2:]
    assert "최소 준비 기간 14일" in ready.reason and f"{days}일" in ready.reason
    assert urgency.score == score
    assert "제출 기한은 2027년 1월 25일" in urgency.reason
    assert f"마감까지 {days}일" in urgency.reason
    assert "기한 미확인" not in urgency.reason


def test_future_technology_transfer_deadline_does_not_keep_completed_wording(settings):
    import asyncio

    from app.domains.analysis.schemas.result import Eligibility, Favorability
    from app.domains.analysis.workflow.graph import DocumentAnalysisWorkflow
    from tests.domains.analysis.workflow.test_graph import SequencedRunner, analysis

    settings.data.criteria.urgency_days = 21
    candidate = analysis(Favorability.NOT_APPLICABLE)
    candidate.draft.comparison_summary.application_deadline = (
        "2026-10-29 (목) 23:59:00, 시스템 접수 기준으로 마감되었습니다."
    )
    runner = SequencedRunner([candidate])
    result = asyncio.run(
        DocumentAnalysisWorkflow(
            runner=runner,
            max_attempts=1,
            analysis_date=date(2026, 10, 23),
        ).analyze(document().model_copy(update={"evaluation_settings": settings}))
    )

    assert runner.call_count == 1
    assert result.comparison_summary.application_deadline == (
        "2026-10-29 (목) 23:59:00, 시스템 접수 기준 마감입니다."
    )
    urgency = next(d for d in result.opportunity.dimensions if d.type == "URGENCY")
    assert urgency.score == 100
    assert "마감까지 6일" in urgency.reason
    assert result.eligibility == Eligibility.REVIEW_REQUIRED


@pytest.fixture
def feasibility(settings):
    from app.domains.analysis.context.evaluation_settings import RegisteredProject
    from app.domains.analysis.schemas.feasibility import FeasibilityEvidence

    settings.data.criteria.preparation_days = 21
    settings.data.company.projects = [
        RegisteredProject(
            title="공정 AI 구축",
            description="완료한 구축 실적입니다.",
            status="COMPLETED",
        )
    ]
    return FeasibilityEvidence.model_validate(
        {
            "eligibility": {"status": "CONFIRMED", "evidence": "신청 자격 증빙이 확인되었습니다."},
            "technology": {"status": "DIRECT", "evidence": "등록된 공정 AI 기술로 대응합니다."},
            "experience": {
                "status": "VERIFIED",
                "evidence": "완료 실적의 공고상 인정이 확인되었습니다.",
            },
            "staffing": {
                "status": "AVAILABLE",
                "evidence": "투입 가능한 전담 인력이 확인되었습니다.",
            },
            "prerequisites": {
                "status": "CONFIRMED",
                "partner": "NOT_REQUIRED",
                "evidence": "필수 서류를 갖추었으며 공동 참여 의무가 없습니다.",
            },
        }
    )


def scored_feasibility(settings, feasibility, deadline="2026-12-17", eligibility="ELIGIBLE"):
    result = finalize_configured_score(
        assessment("준비 기간이 충분한 것으로 판단합니다.", 100),
        settings,
        deadline,
        date(2026, 11, 26),
        evidence=feasibility,
        eligibility=eligibility,
    )
    return next(item for item in result.dimensions if item.type == "FEASIBILITY")


@pytest.mark.parametrize(
    "deadline,score,phrase",
    [
        ("2026-12-15", 85, "19일로, 설정한 최소 준비 기간 21일보다 2일 부족"),
        ("2026-12-17", 100, "21일로 최소 준비 기간 21일을 충족"),
        ("2026-11-26", 85, "21일 부족"),
        ("2026-11-25", 20, "신청 마감일이 지나"),
        ("상시 접수, 예산 소진 시 마감", 90, "최소 준비 기간 21일"),
        ("신청 마감일 미확인", 90, "최소 준비 기간 21일"),
    ],
)
def test_preparation_time_and_reason_are_computed_together(
    settings, feasibility, deadline, score, phrase
):
    result = scored_feasibility(settings, feasibility, deadline)
    assert result.score == score
    assert phrase in result.reason
    assert "준비 기간이 충분한 것으로 판단" not in result.reason


@pytest.mark.parametrize(
    "eligibility,status,partner,expected",
    [
        ("INELIGIBLE", "CONFIRMED", "NOT_REQUIRED", 20),
        ("ELIGIBLE", "UNMET", "NOT_REQUIRED", 20),
        ("REVIEW_REQUIRED", "CONFIRMED", "NOT_REQUIRED", 45),
        ("ELIGIBLE", "UNKNOWN", "NOT_REQUIRED", 45),
        ("ELIGIBLE", "CONFIRMED", "UNKNOWN", 45),
        ("ELIGIBLE", "CONFIRMED", "UNMET", 20),
        ("ELIGIBLE", "CONFIRMED", "CONFIRMED", 100),
    ],
)
def test_disqualification_and_uncertain_eligibility_caps(
    settings, feasibility, eligibility, status, partner, expected
):
    feasibility.eligibility.status = status
    feasibility.prerequisites.partner = partner
    result = scored_feasibility(settings, feasibility, eligibility=eligibility)
    assert result.score == expected
    assert "점으로 제한" not in result.reason and "세부 점수" not in result.reason


@pytest.mark.parametrize(
    "status,expected", [("COMPLETED", 100), ("IN_PROGRESS", 80), ("PLANNED", 80)]
)
def test_only_completed_projects_can_receive_experience_points(
    settings, feasibility, status, expected
):
    settings.data.company.projects[0].status = status
    assert scored_feasibility(settings, feasibility).score == expected


def test_registered_projects_and_unknown_staff_are_not_verified(settings, feasibility):
    feasibility.experience.status = "REGISTERED"
    feasibility.experience.evidence = "공정 AI 실적의 인정 범위를 확인해야 합니다."
    feasibility.staffing.status = "UNKNOWN"
    result = scored_feasibility(settings, feasibility)
    assert result.score == 80
    assert "공정 AI 실적의 인정 범위를 확인해야 합니다." in result.reason
    assert "실제 투입할 인력" in result.reason


def test_staffing_detail_and_cap_are_readable_and_consistent(settings, feasibility):
    feasibility.staffing.evidence = "연구원 3명을 투입할 수 있습니다."
    feasibility.eligibility.status = "UNKNOWN"
    feasibility.eligibility.evidence = "1단계 지원 이력을 확인해야 합니다."
    result = scored_feasibility(settings, feasibility)
    assert sum(item.score for item in result.breakdown) == 80
    assert "연구원 3명" in result.reason and "80점" not in result.reason and result.score == 45
    assert "45점으로 제한" not in result.reason and "신청 자격:" not in result.reason
    assert all(item.description.endswith("니다.") for item in result.breakdown)


def test_unknown_preparation_and_unavailable_staff(settings, feasibility):
    settings.data.criteria.preparation_days = None
    assert scored_feasibility(settings, feasibility).score == 90
    feasibility.staffing.status = "UNAVAILABLE"
    assert scored_feasibility(settings, feasibility).score == 85


def test_partner_preference_is_not_partner_availability(settings, feasibility):
    settings.data.criteria.participation_mode = "CONSORTIUM"
    feasibility.technology.status = "PARTNER"
    feasibility.prerequisites.partner = "UNKNOWN"
    result = scored_feasibility(settings, feasibility)
    assert result.score == 45
    assert result.breakdown[1].score == 0 and "필수 파트너" in result.reason


def test_missing_evidence_cannot_keep_model_score_and_legacy_stays_unchanged(settings):
    result = scored_feasibility(settings, None)
    assert result.score <= 45
    original = assessment(score=93)
    legacy = finalize_configured_score(original, None, "2026-12-15", date(2026, 11, 26))
    assert legacy == original
    assert legacy.scoring_policy_version == 0


def test_long_evidence_fits_callback_and_does_not_mutate_input(settings, feasibility):
    ending = "부족하지 않습니다."
    for name in ("eligibility", "technology", "experience", "staffing", "prerequisites"):
        getattr(feasibility, name).evidence = "가" * (45 - len(ending)) + ending
    feasibility.prerequisites.partner = "UNKNOWN"
    feasibility.eligibility.status = "UNKNOWN"
    settings.data.criteria.participation_mode = "SOLO"
    before = feasibility.model_dump()
    result = scored_feasibility(settings, feasibility, "2026-12-15")
    assert len(result.reason) <= 500
    assert ending in result.reason
    assert feasibility.model_dump() == before


def preference_scores(
    settings, feasibility, source, *, industry=None, title=None, attachments=None, **other
):
    from app.domains.analysis.schemas.feasibility import ConfiguredOpportunityAssessment
    from app.domains.analysis.workflow.preference_scoring import configured_dimensions

    empty = dict(selected="", quote="", status="NONE", focus="")
    values = {
        "industry": industry or dict(selected="", quote="", status="NONE"),
        "task": empty, "role": empty, "goal": empty, "business_type": empty,
        "promotion_only": False, "feasibility": feasibility,
        "urgency": {"score": 10, "reason": "신청 마감일이 명시되지 않았습니다."},
    }
    notice = document()
    notice = notice.model_copy(update={
        "evaluation_settings": settings, "content_text": source, "attachments": attachments or [],
        "title": title or notice.title,
    })
    return configured_dimensions(notice, ConfiguredOpportunityAssessment(**(values | other)))[:2]


@pytest.mark.parametrize("targets", ["반도체", "반도체, 디스플레이, 철강"])
def test_one_or_multiple_exact_targets_earn_full_industry_credit(settings, feasibility, targets):
    settings.data.criteria.industries = ["반도체", "디스플레이", "철강", "조선"]
    source = f"지원 분야: {targets}. 모집 역할: 기술·서비스 공급기업."
    fit, _ = preference_scores(settings, feasibility, source, role=dict(
        selected="기술·서비스 공급기업", quote="모집 역할: 기술·서비스 공급기업",
        status="DIRECT", focus="기술·서비스 공급기업",
    ))
    assert [item["score"] for item in fit["breakdown"]] == [40, 0, 20]
    assert targets in fit["reason"] and "조선" not in fit["reason"]
    assert fit["score"] == 40 and "40점으로 제한" not in fit["reason"]


@pytest.mark.parametrize("source, quote", [
    ("지원 분야: 반도체 제외", "지원 분야: 반도체"),
    ("지원 분야: 반도체 지원 불가", "지원 분야: 반도체"),
    ("전년도 지원 분야: 반도체", "지원 분야: 반도체"),
    ("예시: 지원 분야: 반도체", "지원 분야: 반도체"),
    ("지원 분야: 디스플레이", "지원 분야: 반도체"),
    ("예시: 반도체 공정 개선", "예시: 반도체 공정 개선"),
    ("전년도 선정 사례: 반도체", "전년도 선정 사례: 반도체"),
    ("반도체 산업 동향 분석", "반도체 산업 동향 분석"),
    ("지원 분야: 조선시대 문화재", "지원 분야: 조선시대 문화재"),
])
def test_non_targets_never_earn_industry_points(settings, feasibility, source, quote):
    settings.data.criteria.industries = ["반도체", "조선"]
    fit, _ = preference_scores(settings, feasibility, source, industry=dict(
        selected="반도체", quote=quote, status="DIRECT",
    ))
    assert fit["breakdown"][0]["score"] == 0
    assert fit["breakdown"][0]["quote"] == ""


def test_cvc_target_list_does_not_import_steel_from_company_projects(settings, feasibility):
    from app.domains.analysis.schemas.feasibility import ConfiguredOpportunityAssessment
    from app.domains.analysis.schemas.request import AnalysisAttachmentRequest
    from app.domains.analysis.workflow.preference_scoring import configured_dimensions

    targets = (
        "(지원분야) 국가첨단전략산업 6개 분야"
        "(반도체, 디스플레이, 이차전지, 첨단바이오, 로봇, 방산)"
    )
    source = document().model_copy(update={
        "evaluation_settings": settings, "content_text": "철강 기업의 기존 실적입니다.",
        "attachments": [AnalysisAttachmentRequest(attachment_id=1, file_name="공고.hwpx",
                        extracted_text="□ " + targets + " □ (지원대상) 중소·중견기업")],
    })
    empty = dict(selected="", quote="", status="NONE", focus="")
    facts = ConfiguredOpportunityAssessment(
        industry=dict(selected="철강", quote="지원분야: 반도체, 디스플레이, 철강", status="DIRECT"),
        task=empty, role=empty, business_type=empty, goal=empty, promotion_only=False,
        feasibility=feasibility, urgency={"score": 10, "reason": "신청 기한을 확인해야 합니다."},
    )
    fit = configured_dimensions(source, facts)[0]
    assert "반도체, 디스플레이" in fit["reason"] and "철강" not in fit["reason"]
    assert fit["breakdown"][0]["score"] == 40
    settings.data.criteria.industries = ["철강"]
    assert configured_dimensions(source, facts)[0]["score"] == 0


def test_regional_table_consortium_and_short_period_in_notice(settings, feasibility):
    settings.data.criteria.roles = ["컨소시엄 참여기업"]
    settings.data.criteria.preparation_days = 14
    notice = (
        "□ 지원 산업분야\n◦ 권역별 성장엔진과 연계한 지역주력산업\n[표]\n"
        "권역명\t성장엔진\t지역주력산업\n동남권\t첨단 조선‧해운\t부산극한용 선박부품\n"
        "[/표]\n3. 신청요건\n□ 지원대상\n중소기업 2개사 이상으로 구성된 컨소시엄 구성하여 신청\n"
        "공정혁신\t생산공정 전환·개선 및 AX·DX 적용"
    )
    focus = "생산공정 전환·개선 및 AX·DX 적용"
    fit, _ = preference_scores(
        settings, feasibility, notice,
        task=dict(status="RELATED", selected="공정 최적화", quote=focus, focus=focus),
        role=dict(status="UNKNOWN", selected="", quote=focus, focus=""),
    )
    assert [item["score"] for item in fit["breakdown"]] == [40, 20, 20]
    assert fit["score"] == 80
    assert all(word in fit["reason"] for word in ("동남권", "조선", "컨소시엄", "공정 최적화"))
    assert "확인하기 어렵" not in fit["reason"]
    assert "컨소시엄" in fit["breakdown"][2]["quote"]

    period = "과제 신청은 2027년 1월 11일 오전 9시부터 1월 22일 오후 6시까지 온라인 접수합니다."
    feasibility.eligibility.status = "UNKNOWN"
    feasibility.eligibility.evidence = "해당 권역 중소기업 두 곳이 함께 신청해야 합니다."
    feasibility.staffing.status = "UNKNOWN"
    result = finalize_configured_score(
        assessment(), settings, period, date(2026, 12, 21), evidence=feasibility,
    )
    ready, urgency = result.dimensions[-2:]
    assert ready.score == 45 and "최소 준비 기간 14일" in ready.reason
    assert "2027년 1월 22일 오후 6시" in urgency.reason
    assert "32일" in urgency.reason and urgency.score == 10
    assert "미확인" not in urgency.reason and "점으로 제한" not in ready.reason


def test_unrelated_table_and_consortium_history_do_not_match(settings, feasibility):
    settings.data.criteria.roles = ["컨소시엄 참여기업"]
    source = (
        "□ 전년도 지원 산업분야\n[표]\n동남권\t조선\n[/표]\n"
        "□ 지원 산업분야\n[표]\n제외\t반도체\n[/표]\n"
        "전년도 컨소시엄 참여 가능 사례입니다. 현재 컨소시엄 신청 불가"
    )
    fit, _ = preference_scores(settings, feasibility, source)
    assert fit["score"] == 0
    assert "확인" not in fit["reason"]


@pytest.mark.parametrize("reverse", [False, True])
def test_archive_best_technology_beats_partial_model_guess(settings, feasibility, reverse):
    from app.domains.analysis.schemas.request import AnalysisAttachmentRequest
    from app.domains.analysis.workflow.preference_evidence import search_preferences

    criteria = settings.data.criteria
    criteria.tasks = ["AI 에이전트", "추천·의사결정", "데이터 분석"]
    criteria.roles = [
        "기술·서비스 공급기업", "기술 도입·수요기업", "주관 연구기관", "공동 연구기관",
        "위탁 수행기관", "컨소시엄 참여기업",
    ]
    if reverse:
        criteria.tasks.reverse()
        criteria.industries.reverse()
        criteria.roles.reverse()
    settings.data.company.projects[0].title = "반도체 장비 OEE 시스템"
    title = "신성장 분야 혁신기업 육성 참여기업 모집"
    body = title + (
        " 공고를 게시합니다.\n모집 분야\t내용\t평가 주관기관\n신안보\t인공지능, 첨단로봇 등"
        "\n* 6월 중 접수 예정\n(지원내용) 기술 수요기관이 구매 의사를 밝히고 개발을 요청합니다."
    )
    archive = AnalysisAttachmentRequest(
        attachment_id=1, file_name="붙임.zip", extracted_text=(
            "안내문\n" * 7000 + "[파일: [붙임1] 신안보 분야 안내.hwpx]\n"
            "< ❶ 신안보 9대 전략분야 >\n[표]\n분야명\t개념\n"
            "인공지능\t정보분석‧예측‧추천‧의사결정‧자율제어 기술\n"
            "반도체\t반도체 공정‧패키징‧테스트\n[/표]\n"
            "< 중기부 공통 지원사업 >\n[표]\n지원대상: 공급기업 모집\n[/표]"
        ),
    )
    request = document().model_copy(update={
        "evaluation_settings": settings, "title": title, "content_text": body,
        "attachments": [archive],
    })
    evidence = search_preferences(request)
    assert evidence.best("task").selected == "추천·의사결정"
    assert set(evidence.hits["role"]) == {"지원사업 수혜기업"}
    prompt = evidence.prompt()
    assert "반도체 공정" in prompt and "추천‧의사결정" in prompt
    assert len(prompt) <= 1150 and "공급기업 모집" not in prompt
    inputs = dict(
        title=title, attachments=[archive],
        task=dict(status="RELATED", selected="AI 에이전트",
                  quote="인공지능, 첨단로봇 등", focus="인공지능"),
        role=dict(status="DIRECT", selected="기술·서비스 공급기업", quote=title, focus="참여기업"),
    )
    fit, _ = preference_scores(settings, feasibility, body, **inputs)
    assert fit["score"] == 80
    assert [x["score"] for x in fit["breakdown"]] == [40, 40, 0]
    assert all(x in fit["reason"] for x in (
        "반도체 장비 OEE 시스템", "추천·의사결정", "데이터 분석", "두 분야", "수혜기업",
    ))
    assert "AI 에이전트" not in fit["reason"]
    inputs["role"]["quote"] = "지원대상: 공급기업 모집"
    assert preference_scores(settings, feasibility, body, **inputs)[0]["score"] == 80
    criteria.roles.append("지원사업 수혜기업")
    settings.data.company.projects[0].status = "IN_PROGRESS"
    fit, _ = preference_scores(settings, feasibility, body, **inputs)
    assert fit["score"] == 100 and "완료 실적" not in fit["reason"]
    assert "수혜기업" in fit["reason"] and "공급기업" not in fit["reason"]


@pytest.mark.parametrize("title, section", [
    ("연구개발사업", "개발 목표"), ("기업 육성", "보유 기술"),
    ("현장 실증", "실증 대상"), ("기술 수요조사", "수요조사 대상 기술"),
    ("교육 프로그램", "교육 주제"), ("분석 용역 입찰", "과업 내용"),
])
def test_technology_in_relevant_notice_section(settings, feasibility, title, section):
    settings.data.criteria.tasks = ["데이터 분석"]
    body = f"{section}: 데이터 분석\n지원 유형: 현장 실증\n지원 혜택: 연구개발비 지원"
    fit, value = preference_scores(settings, feasibility, body, title=title)
    assert fit["breakdown"][1]["score"] == 40 and "데이터 분석" in fit["reason"]
    assert value["score"] == 100


@pytest.mark.parametrize("title, source, role", [
    ("기술 수요조사", "국내기업은 기술 수요조사서를 제출합니다.", "기술 수요조사 제안기업"),
    ("사업화 지원", "사업화 추진기업 모집", "사업화 추진기업"),
    ("실증 모집", "공급기업 모집", "기술·서비스 공급기업"),
])
def test_specific_applicant_roles(settings, feasibility, title, source, role):
    settings.data.criteria.roles = [role]
    fit, _ = preference_scores(settings, feasibility, source, title=title)
    assert fit["breakdown"][2]["score"] == 20


@pytest.mark.parametrize("source", [
    "전년도 지원 분야: 데이터 분석", "모집 분야: 데이터 분석 제외",
    "예시: 보유 기술 데이터 분석", "추진 배경: 데이터 분석",
    "지원 분야\n[파일: 별첨.pdf]\n데이터 분석",
])
def test_non_target_or_separate_file_does_not_match_task(settings, feasibility, source):
    settings.data.criteria.tasks = ["데이터 분석"]
    fit, _ = preference_scores(settings, feasibility, source, title="기업 육성")
    assert fit["breakdown"][1]["score"] == 0


def test_generic_applicant_and_broad_ai_are_not_direct_matches(settings, feasibility):
    fit, _ = preference_scores(
        settings, feasibility, "지원 분야: 인공지능\n참여기업 모집", title="모집 안내",
        task=dict(status="DIRECT", selected="AI 에이전트", quote="지원 분야: 인공지능", focus=""),
        role=dict(status="DIRECT", selected="기술·서비스 공급기업",
                  quote="참여기업 모집", focus=""),
    )
    assert [x["score"] for x in fit["breakdown"]] == [0, 20, 5]


def test_model_cannot_use_a_different_program_or_an_application_form(settings, feasibility):
    source = (
        "공통 지원사업 안내\n[표]\n공급기업 모집\n[/표]\n"
        "[별지 제1호 서식] 신청서\n[표]\n보유 기술: AI 에이전트\n[/표]"
    )
    fit, _ = preference_scores(
        settings, feasibility, source, title="기업 육성",
        role=dict(status="DIRECT", selected="기술·서비스 공급기업",
                  quote="공급기업 모집", focus=""),
    )
    assert [x["score"] for x in fit["breakdown"]] == [0, 0, 5]


@pytest.mark.parametrize("source", [
    "추진 배경: 데이터 분석", "전년도 과업 내용: 데이터 분석", "산업 동향: 데이터 분석",
])
def test_procurement_background_is_not_a_deliverable(settings, feasibility, source):
    settings.data.criteria.tasks = ["데이터 분석"]
    fit, _ = preference_scores(
        settings, feasibility, source, title="시스템 구축 용역",
        task=dict(status="DIRECT", selected="데이터 분석", quote=source, focus="데이터 분석"),
    )
    assert fit["breakdown"][1]["score"] == 0


def test_export_voucher_and_buyer_matching_are_distinct(settings, feasibility):
    settings.data.criteria.business_types = ["연구개발", "판로·수출"]
    settings.data.criteria.goals = ["후속 계약 확대", "신규 고객 확보"]
    source = "선정기업에 수출바우처를 발급합니다.\n해외전시회 운영, 바이어 매칭, 후속 상담"
    _, value = preference_scores(settings, feasibility, source)
    assert [item["score"] for item in value["breakdown"]] == [30, 30]
    assert "수출바우처" in value["reason"] and "바이어 매칭" in value["reason"]
    settings.data.criteria.business_types = ["연구개발"]
    settings.data.criteria.goals = ["후속 계약 확대"]
    assert preference_scores(settings, feasibility, source)[1]["score"] == 0


def test_separate_awards_are_not_guaranteed_and_do_not_mix_goals(settings, feasibility):
    settings.data.criteria.goals = ["신규 고객 확보", "실증 레퍼런스"]
    text = (
        "지원사업 배정 및 우대 혜택\n지원내용: 수출·마케팅 전문가가 처방한 "
        "사업화 프로그램 비용 보조, 수출, 마케팅 등 서비스 지원\n"
        "다른 프로그램\n지원내용: 실증 지원"
    )
    _, value = preference_scores(settings, feasibility, text)
    assert [item["score"] for item in value["breakdown"]] == [15, 30]
    assert "별도로 선정" in value["reason"] and "수출, 마케팅" in value["reason"]
    assert "실증 레퍼런스" not in value["reason"]


@pytest.mark.parametrize("text", [
    "문의처: 수출바우처 지원센터", "신청기업 보유역량 평가항목: 해외 마케팅 경험",
    "개최일정 및 장소\n현장 실증지원센터", "전년도 지원내용: 사업화 프로그램 지원",
    "개인정보 제공 목적: 사업화 지원을 통해 기술사업화 촉진",
    "수출바우처를 지원하지 않습니다.", "지원내용: 해외 마케팅 전문가 초청 세미나",
])
def test_unrelated_benefit_mentions_do_not_score(settings, feasibility, text):
    settings.data.criteria.business_types.append("판로·수출")
    settings.data.criteria.goals.append("신규 고객 확보")
    assert preference_scores(settings, feasibility, text)[1]["score"] == 0


@pytest.mark.parametrize("title, selected", [
    ("공정자동화 구축 지원사업 공고", "데이터 수집"),
    ("공정자동화 구축 지원사업 수정 공고", "공정 자동화"),
])
def test_equivalent_installation_scopes_have_same_score(settings, feasibility, title, selected):
    settings.data.criteria.tasks = ["공정 자동화", "데이터 수집"]
    scope = "센서·데이터 수집장치 추가 설치 등 설비 성능 개선 및 디지털화 지원"
    fit, _ = preference_scores(
        settings, feasibility, f"{title}\n신규 자동화 설비 구축\n{scope}", title=title,
        task=dict(selected=selected, quote="신규 자동화 설비 구축", focus="", status="RELATED"),
    )
    assert fit["breakdown"][1]["score"] == 40
    assert "데이터 수집장치 추가 설치" in fit["reason"]


@pytest.mark.parametrize("table", [False, True])
def test_sample_table_caps_model_and_search_but_not_explicit_work(settings, feasibility, table):
    settings.data.criteria.tasks = ["기술 사업화"]
    row = "기술사업화\t기술이전·IP·SW·데이터 활용, 사업모델 검증"
    source = "구분\t사업내용 (예시)\n제품화\t시제품 제작\n" + row
    if table:
        source = "[표]\n" + source + "\n[/표]"
    source = "지원 분야\n" + source
    task = dict(selected="기술 사업화", quote=row, focus="", status="DIRECT")
    fit, _ = preference_scores(settings, feasibility, source, title="사업화 공고", task=task)
    assert fit["breakdown"][1]["score"] == 20 and "예시" in fit["reason"]
    fit, _ = preference_scores(
        settings, feasibility, source + "\n과업 내용: 기술 사업화", task=task,
    )
    assert fit["breakdown"][1]["score"] == 40


def test_budget_warning_preserves_deadline_and_preparation(settings, feasibility):
    settings.data.criteria.preparation_days = 14
    field = "온라인 신청은 2026년 12월 31일 18시까지이며 예산 소진 시 조기 마감될 수 있습니다."
    result = finalize_configured_score(
        assessment(), settings, field, date(2026, 12, 21), evidence=feasibility,
    )
    ready, urgency = result.dimensions[-2:]
    assert urgency.score == 65 and "10일" in urgency.reason and "예산" in urgency.reason
    assert "4일 부족" in ready.reason


def test_remove_only_redundant_open_statement(applicant):
    from app.domains.analysis.workflow.notice_insights import remove_repetitions

    _, draft = applicant
    section = draft.proposal.sections[1]
    lead = "12월 30일 18시까지 신청할 수 있지만, 마감 뒤에는 추가 접수가 불가합니다."
    condition = "투자심사 접수는 1월 18일까지 별도로 진행합니다."
    repeat = "종료된 접수가 아니므로 현재 신규 신청이 불가능한 상태는 아닙니다."
    section.body = f"{lead} {repeat}\n\n{condition}"
    remove_repetitions([section])
    assert section.body == lead + "\n\n" + condition


@pytest.mark.parametrize("target, industry, points", [
    ("지원 대상: 국내 제조기업", "반도체", 30),
    ("지원 대상: 중소제조기업", "철강", 30),
    ("지원 업종: 전자산업", "디스플레이", 30),
    ("신청 자격: 운송장비 제조업", "조선", 30),
    ("지원 산업: 반도체", "반도체", 40),
    ("지원 대상: 모든 중소기업", "반도체", 0),
    ("지원 대상: 제조업", "물류·운송", 0),
    ("지원 대상: 식품 제조업", "반도체", 0),
    ("지원 대상: 제조업 중 식품기업만", "철강", 0),
    ("전년도 지원 대상: 제조기업", "반도체", 0),
    ("추진 배경: 제조업 전반의 디지털화", "반도체", 0),
    ("지원 대상: 제조업\n제외 업종: 철강", "철강", 0),
])
def test_industry_requires_current_and_applicable_coverage(
    settings, feasibility, target, industry, points
):
    settings.data.criteria.industries = [industry]
    fit, _ = preference_scores(settings, feasibility, target)
    assert fit["breakdown"][0]["score"] == points


def test_no_industry_restriction_keeps_work_and_role_but_exclusion_does_not(settings, feasibility):
    settings.data.criteria.industries = ["철강"]
    body = "과업 범위: 공정 최적화\n공급기업 모집"
    fit, _ = preference_scores(settings, feasibility, "업종 무관\n" + body)
    assert fit["score"] == 60
    fit, _ = preference_scores(settings, feasibility, "지원대상: 제조업\n철강 제외\n" + body)
    assert fit["score"] == 40 and "제외" in fit["reason"]
    fit, _ = preference_scores(settings, feasibility, "지원대상: 제조업\n" + body)
    assert fit["score"] == 90
    fit, _ = preference_scores(settings, feasibility, "지원 분야: 철강\n" + body)
    assert fit["score"] == 100


def test_industry_size_alone_does_not_back_a_model_guess(settings, feasibility):
    quote = "지원 대상: 모든 중소기업"
    fit, _ = preference_scores(settings, feasibility, quote, industry=dict(
        selected="반도체", status="RELATED", quote=quote,
    ))
    assert fit["breakdown"][0]["score"] == 0
    fit, _ = preference_scores(settings, feasibility, "지원 대상: 제조업 (반도체 제외)")
    assert fit["breakdown"][0]["score"] == 30 and "반도체" not in fit["reason"]


@pytest.mark.parametrize("status, partner, points", [
    ("DIRECT", "NOT_REQUIRED", 25), ("MOST", "NOT_REQUIRED", 20),
    ("PARTNER", "CONFIRMED", 15), ("PARTIAL", "UNKNOWN", 10),
    ("PARTNER", "NOT_REQUIRED", 0), ("UNKNOWN", "UNKNOWN", 0),
])
def test_technology_coverage_grades(settings, feasibility, status, partner, points):
    feasibility.technology.status = status
    feasibility.prerequisites.partner = partner
    result = scored_feasibility(settings, feasibility)
    assert result.breakdown[1].score == points
    if partner == "UNKNOWN":
        assert result.score <= 45


@pytest.mark.parametrize("status, points", [("COMPLETED", 10), ("PLANNED", 0), ("IN_PROGRESS", 0)])
def test_hardware_rollout_credits_only_completed_data_work(settings, feasibility, status, points):
    from types import SimpleNamespace

    from app.domains.analysis.schemas.feasibility import RoleMatch
    from app.domains.analysis.workflow.preference_evidence import search_preferences
    from app.domains.analysis.workflow.role_scoring import align_technology

    settings.data.company.technologies = ["데이터 분석", "시스템 통합"]
    settings.data.company.description = "제조 데이터 통합"
    project = settings.data.company.projects[0]
    project.title = "생산설비 모니터링"
    project.status = status
    feasibility.technology.status = "UNKNOWN"
    source = document().model_copy(update={
        "evaluation_settings": settings, "attachments": [],
        "content_text": "지원대상: 도입기업-공급기업 컨소시엄\n설비 구축-시운전-교육 전 과정 수행\n"
                        "지원 내용: 데이터 수집장치 추가 설치",
    })
    facts = SimpleNamespace(
        feasibility=feasibility,
        role=RoleMatch(selected="기술·서비스 공급기업", status="DIRECT",
                       quote="도입기업-공급기업 컨소시엄", focus="공급기업"),
    )
    checked = align_technology(settings, facts, search_preferences(source))
    assert scored_feasibility(settings, checked).breakdown[1].score == points
    assert feasibility.technology.status == "UNKNOWN"


@pytest.mark.parametrize("role, points", [
    ("기술·서비스 공급기업", 0), ("기술 도입·수요기업", 70),
])
def test_only_adopter_receives_plant_productivity_benefit(settings, feasibility, role, points):
    settings.data.criteria.roles = [role]
    settings.data.criteria.goals = ["생산성 향상"]
    text = ("지원대상: 도입기업-공급기업 컨소시엄\n지원내용: 생산설비 구축 지원\n"
            "기대 성과: 도입기업의 생산성 향상")
    _, value = preference_scores(settings, feasibility, text)
    assert value["breakdown"][1]["score"] == points


def test_equipment_and_space_are_distinct_and_validation_is_indirect(settings, feasibility):
    settings.data.criteria.business_types = ["시설·입주"]
    settings.data.criteria.goals = ["실증 레퍼런스"]
    quote = "신규 자동화 설비 구축과 기존 설비 고도화 지원"
    text = f"공급기업 모집\n{quote}\n시운전 및 성과검증"
    mistake = dict(selected="시설·입주", status="RELATED", quote=quote, focus="")
    _, value = preference_scores(settings, feasibility, text, business_type=mistake)
    assert [x["score"] for x in value["breakdown"]] == [0, 30]
    settings.data.criteria.business_types.append("설비·시스템 도입")
    _, value = preference_scores(settings, feasibility, text, business_type=mistake)
    assert [x["score"] for x in value["breakdown"]] == [30, 30]
    _, value = preference_scores(settings, feasibility, "지원 내용: 입주 공간 제공")
    assert value["breakdown"][0]["score"] == 30


def test_work_and_benefits_must_be_selected_and_grounded(settings, feasibility):
    source = "지원 분야: 반도체. AI 에이전트 개발. 연구개발비 최대 5억 원을 지원합니다."
    def match(selected, quote, status="DIRECT", focus=""):
        return dict(selected=selected, quote=quote, status=status, focus=focus)

    fit, value = preference_scores(
        settings, feasibility, source,
        task=match("AI 에이전트", "AI 에이전트 개발", "RELATED"),
        role=match("주관 연구기관", "AI 에이전트 개발"),
        business_type=match("연구개발", "연구개발비 최대 5억 원", focus="10억 원"),
        goal=match("연구개발비 확보", "연구개발비 최대 5억 원", focus="최대 5억 원"),
    )
    assert fit["score"] == 60
    assert value["score"] == 100 and "최대 5억 원" in value["reason"]
    assert "10억 원" not in value["reason"]
    fit, value = preference_scores(
        settings, feasibility, source, task=match("AI 에이전트", "AI 에이전트 서비스 구축"),
        business_type=match("연구개발", "연구개발비 최대 5억 원", "RELATED"),
        goal=match("실증 레퍼런스", "연구개발비 최대 5억 원", "RELATED"), promotion_only=True,
    )
    assert fit["breakdown"][1]["score"] == 0
    assert value["score"] == 40 and "40점으로 제한" not in value["reason"]


@pytest.mark.parametrize("revision", [0, 3])
def test_configured_runner_uses_one_analysis_call_and_preserves_evidence_through_graph(
    settings, feasibility, revision
):
    import asyncio
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from app.domains.analysis.schemas.result import Favorability
    from app.domains.analysis.workflow.agent import LangChainAnalysisRunner
    from app.domains.analysis.workflow.graph import DocumentAnalysisWorkflow
    from tests.domains.analysis.evidence.fakes import collect_all_evidence
    from tests.domains.analysis.workflow.test_graph import analysis

    settings.revision = revision
    if revision:
        feasibility.eligibility.checks = [
            ProfileCheck(kind="TYPE", requirement="중소기업", basis="TODAY"),
        ]
    runner = LangChainAnalysisRunner.__new__(LangChainAnalysisRunner)
    runner._settings = SimpleNamespace(
        max_text_chars=20_000, timeout_seconds=5, model_name="mock-model"
    )
    runner._evidence_agent = SimpleNamespace(collect=collect_all_evidence)
    draft = analysis(Favorability.NOT_APPLICABLE).draft
    draft.comparison_summary.application_deadline = "2026-12-15 마감입니다."
    payload = draft.model_dump()
    connections = [
        "공고의 반도체 지원 분야는 우리 회사가 제조 데이터를 분석해 온 산업과 겹칩니다.",
        "OEE 시스템에서 설비 로그 분석을 자동화했습니다. "
        "이 경험은 장비 가동 이력을 분석하는 역량을 보여줍니다.",
        "진행 중인 예지보전 과제는 분석 범위를 고장 예측까지 넓히고 있습니다. "
        "예측 성능은 아직 검증되지 않았습니다.",
        "사업화 평가에서는 현장 구축 경험이 강점입니다. 반복 판매 실적까지 뒷받침하지는 않습니다.",
    ]
    payload["proposal"]["sections"][0]["body"] = connections
    payload["proposal"]["sections"][1]["body"] = ["주관기관에는 별도의 신청 조건이 적용됩니다."]
    notice = "지원분야: 반도체, 디스플레이. AI 에이전트 개발을 지원합니다."
    empty = {"selected": "", "status": "NONE", "quote": "", "focus": ""}
    payload["opportunity"] = {
        "notice": {
            "action": "APPLICATION", "dates": [], "task_scope": "WORK",
            "benefit_for": "NONE", "outcome_for": "NONE",
            "partnership": "NOT_STATED", "partner_quote": "",
            "preparation": "UNKNOWN", "preparation_quote": "",
        },
        "industry": {"selected": "철강", "status": "DIRECT", "quote": "지원분야: 반도체, 철강"},
        "task": {"selected": "AI 에이전트", "status": "DIRECT", "focus": "AI 에이전트 개발",
                 "quote": "AI 에이전트 개발을 지원합니다."},
        "role": {**empty, "status": "UNKNOWN"},
        "business_type": empty,
        "goal": empty,
        "promotion_only": False,
        "feasibility": feasibility.model_dump(),
    }
    runner._analysis_model = AsyncMock()
    runner._configured_analysis_model = AsyncMock()
    runner._configured_analysis_model.ainvoke.return_value = payload
    runner._assess_legal_risks = AsyncMock(return_value=draft.comparison_summary.legal_risks)
    result = asyncio.run(
        DocumentAnalysisWorkflow(
            runner=runner,
            max_attempts=1,
            analysis_date=date(2026, 11, 26),
        ).analyze(document().model_copy(update={
            "evaluation_settings": settings,
            "content_text": notice + " " + (document().content_text or ""),
        }))
    )

    runner._configured_analysis_model.ainvoke.assert_awaited_once()
    runner._analysis_model.ainvoke.assert_not_awaited()
    runner._assess_legal_risks.assert_awaited_once()
    messages = runner._configured_analysis_model.ainvoke.call_args.args[0]
    assert "opportunity.feasibility" in messages[0]["content"]
    assert "원본 미첨부만으로" in messages[0]["content"]
    assert '"preparationDays": 21' in messages[1]["content"]
    assert "현재 문서의 대조 후보" in messages[1]["content"]
    dimension = next(d for d in result.opportunity.dimensions if d.type == "FEASIBILITY")
    if revision:
        assert result.eligibility == Eligibility.ELIGIBLE
        assert "기업 유형 요건을 충족합니다" in result.proposal.sections[1].body
        assert dimension.score == 85
    else:
        assert result.eligibility == Eligibility.REVIEW_REQUIRED
        assert dimension.score == 45
    assert "2일 부족" in dimension.reason
    assert "등록된 공정 AI 기술로 대응합니다." in dimension.reason
    assert dimension.breakdown[1].score == 25
    callback = result.model_dump(mode="json", by_alias=True)
    assert callback["proposal"]["sections"][0]["body"] == "\n\n".join(connections)
    assert isinstance(callback["proposal"]["sections"][1]["body"], str)
    assert callback["opportunity"]["scoringPolicyVersion"] == 19
    assert callback["opportunity"]["scoringEvidence"]["task"]["selected"] == "AI 에이전트"
    assert callback["opportunity"]["scoringEvidence"]["notice"]["task_scope"] == "WORK"
    restored = type(result).model_validate(result.model_dump())
    assert restored.opportunity == result.opportunity
    fit = callback["opportunity"]["dimensions"][0]
    assert fit["score"] == 85
    assert "반도체, 디스플레이" in fit["reason"] and "철강" not in fit["reason"]
    assert fit["breakdown"][0]["quote"] == "지원분야: 반도체, 디스플레이"
    assert callback["opportunity"]["settingsRevision"] == revision
    assert len(callback["opportunity"]["dimensions"]) == 4
    assert "feasibility" not in callback["opportunity"]

    saved = callback["opportunity"]["scoringEvidence"]
    payload["opportunity"]["task"] = empty
    payload["opportunity"]["feasibility"]["technology"]["status"] = "UNKNOWN"
    repeated = document("UNCHANGED_DOCUMENT").model_copy(update={
        "evaluation_settings": settings,
        "content_text": notice + " " + (document().content_text or ""),
        "scoring_evidence": saved,
    })
    again = asyncio.run(DocumentAnalysisWorkflow(
        runner=runner, max_attempts=1, analysis_date=date(2026, 11, 26),
    ).analyze(repeated))
    assert runner._configured_analysis_model.ainvoke.await_count == 2
    assert saved["key"] not in str(runner._configured_analysis_model.ainvoke.call_args)
    assert again.opportunity == result.opportunity


@pytest.fixture
def applicant(settings, feasibility):
    settings.data.company.type = "SME"
    settings.data.company.established_on = date(2021, 7, 27)
    settings.data.company.certifications = [
        RegisteredCertification(
            name="기업부설연구소 인정서", status="HELD", expires_on=date(2029, 12, 21)
        )
    ]
    source = document()
    source.evaluation_settings = settings
    source.content_text = "주관기관은 업력 만 3년 이상, 기업부설연구소 보유 중소기업입니다."
    draft = analysis(Favorability.NOT_APPLICABLE).draft
    draft.comparison_summary.application_deadline = "2026-12-17 마감입니다."
    feasibility.eligibility.checks = [
        ProfileCheck(kind="TYPE", requirement="중소기업", basis="TODAY"),
        ProfileCheck(kind="AGE", requirement="업력 만 3년 이상", basis="DEADLINE"),
        ProfileCheck(kind="CERT", requirement="기업부설연구소", basis="TODAY"),
    ]
    return source, draft


def test_statutory_company_size_preserves_separate_blockers(applicant, feasibility):
    source, draft = applicant
    term = "「중소기업기본법」제2조 및 같은 법 시행령 제3조에 따른 중소기업"
    source.content_text = f"{term}으로 매출 증가율 5% 이상인 기업"
    feasibility.eligibility.checks = [ProfileCheck(kind="TYPE", requirement=term, basis="TODAY")]
    feasibility.eligibility.status = "UNKNOWN"
    feasibility.eligibility.evidence = "매출 증가율 5% 이상 여부를 확인해야 합니다."
    draft.proposal.sections[1].body = (
        f"등록 유형만으로 ‘{term}’ 해당 여부를 알 수 없습니다. 매출 증가율은 별도 요건입니다."
    )
    apply_profile_checks(source, draft, feasibility, date(2026, 11, 26))
    body = draft.proposal.sections[1].body
    assert "기업 유형 요건을 충족합니다" in body and "등록 유형만으로" not in body
    assert "매출 증가율" in body and draft.eligibility == Eligibility.REVIEW_REQUIRED


@pytest.mark.parametrize("term", [
    "중소기업기본법 제2조에 따른 중소기업 중 제조기업", "중소기업기본법 제2조에 따른 소상공인",
    "중소기업기본법 제2조에 따른 중소기업 제외", "중소기업기본법 제2조에 따른 중견기업",
])
def test_company_type_normalization_does_not_drop_other_conditions(term):
    from app.domains.analysis.workflow.profile_checks import allowed_sizes

    assert not allowed_sizes(term)


def test_saved_profile_satisfies_applicant_checks_without_upload(applicant, settings, feasibility):
    source, draft = applicant
    profile = profile_for_settings(settings, date(2026, 11, 26))
    assert "증빙" not in str(profile)
    assert "사용자 등록 보유 정보" in str(profile)
    apply_profile_checks(source, draft, feasibility, date(2026, 11, 26))
    assert draft.eligibility == Eligibility.ELIGIBLE
    body = draft.proposal.sections[1].body
    assert "중소기업" in body and "기업부설연구소 인정서" in body
    assert "2021-07-27" in body and "2026-12-17 기준 만 5년" in body
    assert "2029-12-21" in body
    assert scored_feasibility(settings, feasibility, eligibility=draft.eligibility).score == 100


@pytest.mark.parametrize("missing", ["투자 유치", "공동기관"])
def test_unrelated_blocker_does_not_erase_held_certificate(
    applicant, settings, feasibility, missing
):
    source, draft = applicant
    if missing == "투자 유치":
        feasibility.eligibility.status = "UNKNOWN"
        feasibility.eligibility.evidence = "1단계 지원 이력과 투자 유치 인정 여부가 미확인입니다."
    else:
        feasibility.prerequisites.partner = "UNKNOWN"
    apply_profile_checks(source, draft, feasibility, date(2026, 11, 26))
    assert draft.eligibility == Eligibility.REVIEW_REQUIRED
    result = scored_feasibility(settings, feasibility, eligibility=draft.eligibility)
    assert result.score == 45
    assert "기업부설연구소 인정서’ 보유" in draft.proposal.sections[1].body
    if missing == "투자 유치":
        assert "1단계 지원 이력과 투자 유치" in result.reason
    else:
        assert result.breakdown[0].score == 30 and "필수 파트너" in result.reason


@pytest.mark.parametrize(
    "status,expiry,basis,expected",
    [
        ("HELD", "2026-12-17", "DEADLINE", "CONFIRMED"),
        ("HELD", "2026-12-16", "DEADLINE", "UNKNOWN"),
        ("HELD", "2026-11-25", "TODAY", "UNKNOWN"),
        ("HELD", None, "TODAY", "CONFIRMED"),
        ("HELD", None, "DEADLINE", "UNKNOWN"),
        ("HELD", None, "PUBLISHED", "UNKNOWN"),
        ("NEEDS_VERIFICATION", "2027-01-01", "TODAY", "UNKNOWN"),
        ("EXPIRED", None, "TODAY", "UNKNOWN"),
    ],
)
def test_certificate_status_uses_required_day(
    applicant, settings, feasibility, status, expiry, basis, expected
):
    source, draft = applicant
    cert = settings.data.company.certifications[0]
    cert.status = status
    cert.expires_on = date.fromisoformat(expiry) if expiry else None
    feasibility.eligibility.checks[-1].basis = basis
    apply_profile_checks(source, draft, feasibility, date(2026, 11, 26))
    assert feasibility.eligibility.status == expected
    assert cert.status == status
    if expected == "UNKNOWN":
        assert draft.eligibility == Eligibility.REVIEW_REQUIRED
        assert "인정서’ 보유로 해당 요건을 충족" not in draft.proposal.sections[1].body


@pytest.mark.parametrize("name", ["연구개발전담부서 인정서", "기업부설연구소 인정서 발급 예정"])
def test_related_name_is_not_the_same_credential(applicant, settings, feasibility, name):
    source, draft = applicant
    settings.data.company.certifications[0].name = name
    apply_profile_checks(source, draft, feasibility, date(2026, 11, 26))
    assert draft.eligibility == Eligibility.REVIEW_REQUIRED
    assert feasibility.eligibility.status == "UNKNOWN"


@pytest.mark.parametrize("day,expected", [(16, "UNMET"), (17, "CONFIRMED"), (18, "CONFIRMED")])
def test_company_age_threshold_on_anniversary(applicant, settings, feasibility, day, expected):
    source, draft = applicant
    settings.data.company.established_on = date(2023, 12, 17)
    draft.comparison_summary.application_deadline = f"2026-12-{day} 마감입니다."
    apply_profile_checks(source, draft, feasibility, date(2026, 11, 26))
    assert feasibility.eligibility.status == expected
    if expected == "UNMET":
        assert draft.eligibility == Eligibility.INELIGIBLE
        score = scored_feasibility(settings, feasibility, eligibility=draft.eligibility)
        assert score.score == 20
        assert "업력 3년 이상 요건을 충족하지 못합니다." in score.reason


def test_no_previous_version_or_default_profile_as_proof(applicant, feasibility):
    source, draft = applicant
    source.evaluation_settings.revision = 0
    original = draft.model_copy(deep=True)
    apply_profile_checks(source, draft, feasibility, date(2026, 11, 26))
    assert draft == original
    source.evaluation_settings.revision = 3
    source.content_text = "중소기업 지원사업이며 세부 자격은 별도 안내합니다."
    apply_profile_checks(source, draft, feasibility, date(2026, 11, 26))
    assert draft.eligibility == Eligibility.REVIEW_REQUIRED
    assert "기업부설연구소" not in draft.proposal.sections[1].body


def test_published_day_in_korea_and_current_attachment(applicant, settings, feasibility):
    from datetime import datetime

    from app.domains.analysis.schemas.request import AnalysisAttachmentRequest

    source, draft = applicant
    source.published_at = datetime.fromisoformat("2024-07-26T15:30:00+00:00")
    source.attachments = [AnalysisAttachmentRequest(
        attachment_id=1, file_name="신청 자격.pdf", extracted_text=source.content_text,
    )]
    source.content_text = "첨부 공고문 참조"
    feasibility.eligibility.checks[1].basis = "PUBLISHED"
    apply_profile_checks(source, draft, feasibility, date(2026, 11, 26))
    assert draft.eligibility == Eligibility.ELIGIBLE
    assert "2024-07-27 기준 만 3년" in draft.proposal.sections[1].body


def test_explicit_ineligibility_is_never_overturned_and_section_stays_whole(
    applicant, feasibility
):
    source, draft = applicant
    draft.eligibility = Eligibility.INELIGIBLE
    original = "가" * 995 + "입니다."
    draft.proposal.sections[1].body = original
    apply_profile_checks(source, draft, feasibility, date(2026, 11, 26))
    assert draft.eligibility == Eligibility.INELIGIBLE
    assert draft.proposal.sections[1].body == original


@pytest.mark.parametrize(
    "deadline",
    [
        "연구개발과제는 2027년 1월 11일 16시까지, "
        "KITIA 투자심사는 2027년 1월 18일 15시까지 접수합니다.",
        "2027년 1월 11일 16시까지 IRIS에 온라인 신청해야 합니다. "
        "투자심사는 2027년 1월 18일 15시까지 별도로 접수해야 합니다.",
        "투자심사 신청은 2027년 1월 18일까지입니다. 과제 신청은 2027년 1월 11일까지입니다.",
    ],
)
def test_joint_size_group_and_optional_investor_are_scored_once(
    applicant, feasibility, settings, deadline,
):
    from app.domains.analysis.workflow.graph import _normalize_urgency_score
    from tests.domains.analysis.workflow.test_graph import analysis

    source, draft = applicant
    today = date(2026, 12, 21)
    source.content_text = (
        "주관기관은 기업부설연구소 보유 중소․중견기업입니다. 공동연구개발기관 : (선택) "
        "주관기관에 투자한 CVC의 계열사. 제출서류 주관/공동기관별 PDF 사업자등록증 필수. "
        "지원규모 과제별 5억원 이내. (투자유치금액) 2단계 신청 정부지원연구개발비의 100% 이상."
    )
    draft.comparison_summary.application_deadline = deadline
    draft.comparison_summary.required_partner = "공동연구개발기관 참여는 선택사항입니다."
    draft.comparison_summary.support_scale = "과제당 최대 5억 원이며 수행기간은 12개월입니다."
    draft.proposal.sections[1].body = (
        "1단계 이력과 투자계약을 확인해야 합니다.\n\n"
        "등록 유형만으로 ‘중소·중견기업’ 해당 여부를 알 수 없습니다. "
        "‘기업부설연구소’ 판정에 필요한 기준일이 불분명합니다."
    )
    feasibility.eligibility.checks = [
        ProfileCheck(kind="TYPE", requirement="중소·중견기업", basis="DEADLINE"),
        ProfileCheck(kind="CERT", requirement="기업부설연구소", basis="DEADLINE"),
        ProfileCheck(kind="CERT", requirement="ISO 인증", basis="TODAY", scope="OPTIONAL"),
        ProfileCheck(kind="TYPE", requirement="대기업", basis="TODAY", scope="OTHER_ROLE"),
    ]
    feasibility.eligibility.status = "UNKNOWN"
    feasibility.eligibility.evidence = "1단계 사업 참여 이력이 미확인입니다."
    feasibility.prerequisites.partner = "UNKNOWN"
    feasibility.prerequisites.status = "UNKNOWN"
    feasibility.prerequisites.evidence = "공동기관 확보 여부가 확인되지 않았습니다."
    apply_profile_checks(source, draft, feasibility, today)
    candidate = analysis(Favorability.NOT_APPLICABLE)
    candidate.draft.comparison_summary = draft.comparison_summary
    _normalize_urgency_score(candidate, today)
    result = finalize_configured_score(
        candidate.draft.opportunity, settings, deadline, today,
        evidence=feasibility, eligibility=draft.eligibility,
    )
    body = draft.proposal.sections[1].body
    assert "중소·중견기업" in body and "인정서’ 보유" in body and "선택 사항" in body
    assert "최소 5억 원" in body
    assert "대기업" not in body and "ISO" not in body
    assert "기준일" not in body
    assert "해당 여부를 알 수 없습니다" not in body and "1단계 이력과 투자계약" in body
    assert "마감까지 21일" in result.dimensions[-1].reason
    score = next(d for d in result.dimensions if d.type == "FEASIBILITY")
    assert feasibility.prerequisites.partner == "NOT_REQUIRED"
    assert feasibility.prerequisites.status == "CONFIRMED"
    assert "파트너" not in score.reason and "1단계" in score.reason
    assert "21일로" in score.reason and score.score == 45


@pytest.mark.parametrize(
    "category,term,status",
    [
        ("MID_SIZED", "중소기업 또는 중견기업", "CONFIRMED"),
        ("SME", "중소·중견기업", "CONFIRMED"),
        ("SME", "중견기업", "UNMET"),
        ("LARGE", "중소기업/중견기업", "UNMET"),
        ("SME", "중소기업 중 제조업체", "UNKNOWN"),
    ],
)
def test_size_categories_match_whole_alternatives(settings, category, term, status):
    from app.domains.analysis.workflow.profile_checks import resolve_profile_check

    settings.data.company.type = category
    check = ProfileCheck(kind="TYPE", requirement=term, basis="DEADLINE")
    assert resolve_profile_check(settings.data.company, check, None).status == status


def test_required_partner_is_preserved_even_if_another_role_is_optional(applicant, feasibility):
    source, draft = applicant
    source.content_text += " 공동연구개발기관 - (필수) 사업화 기관. 공동기관은 선택 사항입니다."
    draft.comparison_summary.required_partner = (
        "비즈니스 엑셀러레이터가 공동연구개발기관으로 1개 이상 필수 참여해야 합니다."
    )
    apply_profile_checks(source, draft, feasibility, date(2026, 11, 26))
    assert feasibility.prerequisites.partner == "UNKNOWN"
    assert draft.eligibility == Eligibility.REVIEW_REQUIRED


def test_evidence_sentences_fit_without_partial_words(settings, feasibility):
    feasibility.eligibility.evidence = "필수 투자 이력은 미확인입니다. 1단계 지원 및 정"
    feasibility.eligibility.status = "UNKNOWN"
    feasibility.experience.evidence = "등록 이력은 있으나 해당 사업 실적은 확인되지 않"
    for key in ("staffing", "technology", "prerequisites"):
        getattr(feasibility, key).evidence = "가" * 85 + "입니다."
    score = scored_feasibility(settings, feasibility)
    assert len(score.reason) <= 500
    assert "필수 투자 이력은 미확인입니다" in score.reason
    assert "지원 및 정" not in score.reason and "해당 사업 실적은 확인되지 않" not in score.reason
    assert score.reason.endswith(".") and "점으로 제한" not in score.reason


def test_unconfirmed_separate_document_is_not_missing_eligibility(
    applicant, settings, feasibility
):
    source, draft = applicant
    feasibility.prerequisites.status = "UNKNOWN"
    feasibility.prerequisites.evidence = "필수 제출서류 중 협약서 준비는 미확인입니다."
    apply_profile_checks(source, draft, feasibility, date(2026, 11, 26))
    score = scored_feasibility(settings, feasibility, eligibility=draft.eligibility)
    assert draft.eligibility == Eligibility.ELIGIBLE
    assert score.score == 95 and "협약서 준비" in score.reason


def test_cvc_insights_add_only_missing_information_beside_the_matching_condition(
    applicant, settings, feasibility,
):
    source, draft = applicant
    settings.data.company.certifications[0].expires_on = None
    source.content_text = (
        "기업부설연구소 보유 중소·중견기업. 공동연구개발기관 참여는 선택 사항입니다. "
        "과제별 5억 원 이내. (투자유치금액) 2단계 신청 정부지원연구개발비의 100% 이상."
    )
    feasibility.eligibility.checks = [
        ProfileCheck(kind="TYPE", requirement="중소·중견기업", basis="TODAY"),
        ProfileCheck(kind="CERT", requirement="기업부설연구소", basis="DEADLINE"),
    ]
    draft.comparison_summary.application_deadline = "2027-01-11"
    draft.comparison_summary.support_scale = "과제당 최대 5억 원입니다."
    draft.comparison_summary.required_partner = "공동연구개발기관 참여는 선택 사항입니다."
    lead = ("주관기관은 2025년 1단계 지원기업이어야 합니다. "
            "우리 회사 정보에서 해당 이력이 확인되지 않습니다.")
    contract = "2025년 4월 1일부터 2026년 12월 31일까지 발행한 보통주 또는 우선주만 인정합니다."
    rate = "투자유치 금액은 신청 정부지원연구개발비의 100% 이상이어야 합니다."
    exception = "공동연구개발기관의 투자금은 합산하지 않습니다."
    profile = ("우리 회사 정보에는 중소기업과 기업부설연구소 인정서가 등록되어 있어 "
               "기업 유형 및 연구소 보유 요건에 부합합니다.")
    partner = "공동연구개발기관으로 CVC 계열사가 선택적으로 참여할 수 있습니다."
    deadlines = "과제 마감은 1월 11일 16시입니다. 투자심사는 1월 18일 15시까지 별도로 신청합니다."
    section = draft.proposal.sections[1]
    section.body = f"{lead}\n\n{contract} {rate} {exception}\n\n{profile} {partner}\n\n{deadlines}"
    apply_profile_checks(source, draft, feasibility, date(2026, 12, 21))
    paragraphs = section.body.split("\n\n")
    assert paragraphs[0] == lead and paragraphs[-1] == deadlines
    assert paragraphs[1].startswith(f"{contract} {rate} 예를 들어")
    assert "최소 5억 원" in paragraphs[1] and paragraphs[1].endswith(exception)
    assert paragraphs[2].startswith(profile) and paragraphs[2].endswith(partner)
    assert "2027-01-11 기준 유효 여부" in paragraphs[2]
    for fact in ("중소기업", "연구소 보유", "선택", "100%", "최소 5억 원"):
        assert section.body.count(fact) == 1
    assert len(paragraphs) == 4
    assert draft.eligibility == Eligibility.REVIEW_REQUIRED
    once = section.body
    apply_profile_checks(source, draft, feasibility, date(2026, 12, 21))
    assert section.body == once


def test_first_insight_covers_company_type_but_not_separate_expiry_or_other_conditions(
    applicant, feasibility,
):
    source, draft = applicant
    feasibility.eligibility.checks = feasibility.eligibility.checks[::2]
    first, second = draft.proposal.sections
    first.body = "회사는 중소기업으로 등록되어 있어 공고의 기업 유형 요건에 부합합니다."
    ownership = "우리 회사 정보에 기업부설연구소 인정서 보유 사실이 등록돼 있습니다."
    condition = "비상장 여부와 제조업 등록 여부는 별도 확인이 필요합니다."
    second.body = f"{ownership} {condition}"
    apply_profile_checks(source, draft, feasibility, date(2026, 11, 26))
    assert "중소기업" not in second.body
    assert second.body.startswith(ownership) and second.body.endswith(condition)
    assert "유효기한은 2029-12-21" in second.body
    assert second.body.count("보유") == 1


@pytest.mark.parametrize("existing,needs_detail", [
    ("회사는 중소기업으로 등록돼 있지만, 1단계 지원 이력은 확인되지 않습니다.", False),
    ("주관기관은 중소기업이어야 하며 1단계 지원 이력이 있어야 합니다.", True),
    ("공동연구개발기관은 등록된 중소기업이어야 합니다.", True),
])
def test_type_coverage_requires_a_company_fact(applicant, feasibility, existing, needs_detail):
    source, draft = applicant
    feasibility.eligibility.checks = feasibility.eligibility.checks[:1]
    section = draft.proposal.sections[1]
    section.body = existing
    apply_profile_checks(source, draft, feasibility, date(2026, 11, 26))
    assert section.body.startswith(existing)
    assert ("기업 유형 요건을 충족합니다." in section.body) is needs_detail


def test_existing_investment_example_not_repeated_and_different_amount_stays(
    applicant, feasibility,
):
    source, draft = applicant
    source.content_text = "과제별 5억원 이내. (투자유치금액) 신청 정부지원연구개발비의 70% 이상."
    draft.comparison_summary.support_scale = "과제당 최대 5억 원입니다."
    feasibility.eligibility.checks = []
    low = "정부지원금 2억 원을 신청하면 투자금액은 최소 1.4억 원입니다."
    high = "정부지원금 5억 원을 신청하면 투자금액은 최소 3.5억 원입니다."
    section = draft.proposal.sections[1]
    section.body = f"{low} {high}"
    apply_profile_checks(source, draft, feasibility, date(2026, 11, 26))
    assert section.body == f"{low} {high}"
    section.body = low
    apply_profile_checks(source, draft, feasibility, date(2026, 11, 26))
    assert section.body.startswith(low) and "최소 3.5억 원" in section.body


def test_unrelated_grant_or_competing_rates_do_not_generate_investment_examples():
    from app.domains.analysis.workflow.profile_checks import investment_example

    support = "과제당 최대 5억 원입니다."
    cap = "과제별5억원이내"
    assert not investment_example(support, [cap, "정부지원비율은100%이상"])
    assert not investment_example(support, [cap, "투자유치금액)신청정부지원연구개발비의70%이상",
                                            "투자유치금액)신청정부지원연구개발비의100%이상"])
