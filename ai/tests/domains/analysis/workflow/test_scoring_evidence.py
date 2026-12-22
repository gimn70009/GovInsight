from datetime import date

import pytest

from app.domains.analysis.schemas.feasibility import ConfiguredOpportunityAssessment
from app.domains.analysis.schemas.request import AnalysisChangeType, AnalysisDocumentRequest
from app.domains.analysis.schemas.result import OpportunityAssessment
from app.domains.analysis.workflow.configured_scoring import finalize_configured_score
from app.domains.analysis.workflow.preference_scoring import configured_dimensions
from app.domains.analysis.workflow.scoring_evidence import stabilize_scoring
from tests.domains.analysis.workflow import test_configured_scoring as scoring
from tests.domains.analysis.workflow.test_graph import document_with_application_template

settings = scoring.settings
feasibility = scoring.feasibility


@pytest.fixture
def repeat(settings, feasibility):
    notice = document_with_application_template()
    notice.evaluation_settings = settings
    notice.title = "제조 창업 활성화 지원사업 공고"
    notice.content_text = "제조 창업기업의 생산 방식 개선 및 시제품 제작 비용을 지원합니다."
    empty = dict(selected="", quote="", focus="", status="NONE")
    first = ConfiguredOpportunityAssessment(
        industry=empty,
        task=dict(
            selected="공정 최적화",
            quote=notice.content_text,
            focus="생산 방식 개선",
            status="RELATED",
        ),
        role=empty,
        business_type=dict(
            selected="사업화·제품화",
            quote=notice.content_text,
            focus="시제품 제작",
            status="DIRECT",
        ),
        goal=empty,
        promotion_only=False,
        urgency=dict(score=10, reason="신청 마감일이 명시되지 않았습니다."),
        feasibility=feasibility,
    )
    _, saved = stabilize_scoring(notice, first)
    payload = notice.model_dump(mode="json", by_alias=True)
    payload.update(
        changeType="UNCHANGED_DOCUMENT",
        scoringEvidence=saved.model_dump(mode="json"),
        detectionId=42,
    )
    second = first.model_copy(deep=True)
    second.task.status = second.business_type.status = "NONE"
    second.feasibility.technology.status = "UNKNOWN"
    second.feasibility.experience.status = "NONE"
    return AnalysisDocumentRequest.model_validate(payload), first, second


def test_repeat_rechecks_quotes_and_keeps_only_static_judgments(repeat):
    notice, first, second = repeat
    second.feasibility.eligibility.status = "UNMET"
    second.feasibility.staffing.status = "UNAVAILABLE"
    second.feasibility.prerequisites.partner = "UNMET"
    second.urgency.score = 35
    facts, saved = stabilize_scoring(notice, second)
    assert "scoringEvidence" not in notice.model_dump(by_alias=True)
    assert "scoringEvidence" not in OpportunityAssessment.model_json_schema()["properties"]
    assert not {"urgency", "staffing", "prerequisites", "eligibility"} & saved.model_dump().keys()
    assert facts.feasibility.technology == first.feasibility.technology
    assert facts.feasibility.experience == first.feasibility.experience
    assert facts.feasibility.eligibility.status == "UNMET"
    assert facts.feasibility.prerequisites.partner == "UNMET"
    assert facts.feasibility.staffing.status == "UNAVAILABLE"
    assert facts.urgency.score == 35
    dims = configured_dimensions(notice, facts)
    assert dims[:2] == configured_dimensions(notice, first)[:2]
    assert dims[:2] != configured_dimensions(notice, second)[:2]
    assert dims[0]["breakdown"][1]["score"] == 20
    assert dims[1]["breakdown"][0]["score"] == 30
    result = finalize_configured_score(
        OpportunityAssessment(dimensions=dims),
        notice.evaluation_settings,
        "2027-01-11",
        date(2027, 1, 10),
        evidence=facts.feasibility,
        eligibility="INELIGIBLE",
    )
    assert result.dimensions[-1].score == 100
    assert result.dimensions[-2].score <= 20
    notice.scoring_evidence["task"]["quote"] = "공고에 없는 과업"
    checked, _ = stabilize_scoring(notice, second)
    assert configured_dimensions(notice, checked)[0]["breakdown"][1]["score"] == 0


@pytest.mark.parametrize(
    "change",
    [
        "revision",
        "company",
        "criteria",
        "text",
        "attachment",
        "document",
        "version",
        "updated",
        "invalid",
        "policy",
    ],
)
def test_discard_baseline_when_inputs_change(repeat, change, monkeypatch):
    notice, _, second = repeat
    if change == "revision":
        notice.evaluation_settings.revision += 1
    elif change == "company":
        notice.evaluation_settings.data.company.description += "추가 실적"
    elif change == "criteria":
        notice.evaluation_settings.data.criteria.urgency_days += 1
    elif change == "text":
        notice.content_text += "수정 공고"
    elif change == "attachment":
        notice.attachments[0].extracted_text += "복구한 원문"
    elif change == "document":
        notice.document_id += 1
    elif change == "version":
        notice.version_id += 1
    elif change == "updated":
        notice.change_type = AnalysisChangeType.UPDATED_DOCUMENT
    elif change == "invalid":
        del notice.scoring_evidence["task"]
    elif change == "policy":
        monkeypatch.setattr(
            "app.domains.analysis.workflow.scoring_evidence.SCORING_POLICY_VERSION", 18
        )
    facts, saved = stabilize_scoring(notice, second)
    assert facts == second
    assert saved.task.status == "NONE"
