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
    assert result.scoring_policy_version == 3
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
    assert "남은 6일" in urgency.reason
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
        ("상시 접수, 예산 소진 시 마감", 90, "충족 여부를 확인"),
        ("신청 마감일 미확인", 90, "충족 여부를 확인"),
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
    assert ("점수를 제한" in result.reason) == (expected < 100)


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
    feasibility.staffing.status = "UNKNOWN"
    result = scored_feasibility(settings, feasibility)
    assert result.score == 80
    assert "인정 범위 미확인" in result.reason
    assert "투입 인력은 미확인" in result.reason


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
    assert "기술 대응: 미확인" in result.reason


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
    payload["opportunity"] = {
        "dimensions": [
            d.model_dump() for d in draft.opportunity.dimensions if d.type != "FEASIBILITY"
        ],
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
        ).analyze(document().model_copy(update={"evaluation_settings": settings}))
    )

    runner._configured_analysis_model.ainvoke.assert_awaited_once()
    runner._analysis_model.ainvoke.assert_not_awaited()
    runner._assess_legal_risks.assert_awaited_once()
    messages = runner._configured_analysis_model.ainvoke.call_args.args[0]
    assert "opportunity.feasibility" in messages[0]["content"]
    assert "원본 미첨부만으로" in messages[0]["content"]
    assert '"preparationDays": 21' in messages[1]["content"]
    dimension = next(d for d in result.opportunity.dimensions if d.type == "FEASIBILITY")
    if revision:
        assert result.eligibility == Eligibility.ELIGIBLE
        assert "기업 유형 요건을 충족합니다" in result.proposal.sections[1].body
        assert dimension.score == 85
    else:
        assert result.eligibility == Eligibility.REVIEW_REQUIRED
        assert dimension.score == 45
    assert "2일 부족" in dimension.reason
    assert "기술 대응: 직접 대응" in dimension.reason
    callback = result.model_dump(mode="json", by_alias=True)
    assert callback["proposal"]["sections"][0]["body"] == "\n\n".join(connections)
    assert isinstance(callback["proposal"]["sections"][1]["body"], str)
    assert callback["opportunity"]["scoringPolicyVersion"] == 3
    assert callback["opportunity"]["settingsRevision"] == revision
    assert len(callback["opportunity"]["dimensions"]) == 4
    assert "feasibility" not in callback["opportunity"]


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
        assert "신청 자격: 충족" in result.reason and "필수 파트너 미확인" in result.reason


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
        assert "업력 3년 이상 미충족" in score.reason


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
    assert "남은 21일" in result.dimensions[-1].reason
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
    assert "지원 및 정" not in score.reason and "확인되지 않" not in score.reason
    assert score.reason.endswith(".") and "점수를 제한" in score.reason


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
    lead = "주관기관은 2025년 1단계 지원기업이어야 합니다. 우리 회사 정보에서 해당 이력이 확인되지 않습니다."
    contract = "2025년 4월 1일부터 2026년 12월 31일까지 발행한 보통주 또는 우선주만 인정합니다."
    rate = "투자유치 금액은 신청 정부지원연구개발비의 100% 이상이어야 합니다."
    exception = "공동연구개발기관의 투자금은 합산하지 않습니다."
    profile = "우리 회사 정보에는 중소기업과 기업부설연구소 인정서가 등록되어 있어 기업 유형 및 연구소 보유 요건에 부합합니다."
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


def test_existing_investment_example_not_repeated_and_different_amount_stays(applicant, feasibility):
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
