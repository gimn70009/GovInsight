from datetime import date

import pytest

from app.domains.analysis.workflow.profile_checks import (
    apply_profile_checks,
    optional_participation,
)
from tests.domains.analysis.workflow import test_configured_scoring as scoring

settings = scoring.settings
feasibility = scoring.feasibility
applicant = scoring.applicant

OPTION = "타 기관과의 컨소시엄은 선택할 수 있으며, 구성하는 경우 양쪽 모두 자격을 갖춰야 합니다."
PERMISSION = "대학, 민간 등 타 기관과 협력(컨소시엄)하여 사업신청 가능"
OBLIGATION = (
    "신청기관과 협력기관 모두 해당 기관 유형별 신청 자격을 충족해야 하며, "
    "협력기관 구성 여부는 확인되지 않습니다."
)


def test_optional_partner_is_not_a_missing_prerequisite(applicant, settings, feasibility):
    source, draft = applicant
    source.content_text += PERMISSION
    draft.comparison_summary.required_partner = OPTION
    draft.proposal.sections[1].body = "신용평가등급을 확인해야 합니다. 협력기관 구성이 필수입니다."
    feasibility.prerequisites.status = feasibility.prerequisites.partner = "UNKNOWN"
    feasibility.prerequisites.evidence = OBLIGATION
    apply_profile_checks(source, draft, feasibility, date(2026, 11, 26))
    result = scoring.scored_feasibility(settings, feasibility, eligibility=draft.eligibility)
    assert feasibility.prerequisites.partner == "NOT_REQUIRED"
    assert feasibility.prerequisites.status == "CONFIRMED"
    assert result.score == 100 and "필수 파트너" not in result.reason
    body = draft.proposal.sections[1].body
    assert "공동 참여는 선택 사항" in body and "신용평가" in body
    assert "공동연구개발기관" not in body and "필수입니다" not in body


@pytest.mark.parametrize("required", [
    "컨소시엄을 구성하여야 합니다.",
    "공동연구개발기관 참여 필수",
    "단독 신청은 불가합니다.",
    "컨소시엄으로만 신청 가능",
    "참여기업 2개사 이상이 필수입니다.",
])
def test_permission_cannot_override_mandatory_roles(required):
    sources = [PERMISSION.replace(" ", ""), required.replace(" ", "")]
    assert not optional_participation(OPTION, sources)


def test_permission_alone_does_not_imply_solo_eligibility():
    assert not optional_participation("공동참여 여부 미확인", [PERMISSION.replace(" ", "")])
    assert not optional_participation(OPTION, ["공동기관별로서류를제출할수있습니다."])


def test_separate_requirement_survives_optional_participation(applicant, feasibility):
    source, draft = applicant
    source.content_text += PERMISSION
    draft.comparison_summary.required_partner = OPTION
    prep = feasibility.prerequisites
    prep.status = "UNMET"
    prep.partner = "UNKNOWN"
    prep.evidence = "신청기관의 필수 인증서가 없습니다. 협력기관 구성 여부는 확인되지 않습니다."
    apply_profile_checks(source, draft, feasibility, date(2026, 11, 26))
    assert prep.partner == "NOT_REQUIRED" and prep.status == "UNMET"
    assert "인증서" in prep.evidence and "협력기관" not in prep.evidence


def test_repeated_group_check_preserves_distinct_preparation(settings, feasibility):
    feasibility.eligibility.status = "UNKNOWN"
    feasibility.eligibility.evidence = "권역 요건과 컨소시엄 구성은 확인되지 않습니다."
    prep = feasibility.prerequisites
    prep.status = prep.partner = "UNKNOWN"
    prep.evidence = (
        "자동제출 동의가 필요하며, 해당 동의와 필수 컨소시엄 구성 여부는 확인되지 않습니다."
    )
    result = scoring.scored_feasibility(settings, feasibility)
    assert result.reason.count("컨소시엄") == 1
    assert "동의 여부는 확인되지 않습니다." in result.reason
    assert "필수 컨소시엄" in result.breakdown[4].description


@pytest.mark.parametrize("status", ["DIRECT", "RELATED"])
def test_promotion_keeps_sales_benefit_only(settings, feasibility, status):
    settings.data.criteria.tasks = ["기술 사업화"]
    settings.data.criteria.business_types = ["판로·수출"]
    settings.data.criteria.goals = ["신규 고객 확보"]
    quote = "기업별 홍보 전시물 제작, 참여성과 홍보"
    fit, value = scoring.preference_scores(
        settings, feasibility, f"{quote}\n지원 내용: 해외 판로개척 지원 및 바이어 매칭",
        title="해외 진출 지원 사업",
        task=dict(selected="기술 사업화", quote=quote, focus=quote, status=status),
    )
    assert fit["breakdown"][1]["score"] == 0
    assert "판로 홍보" in fit["reason"]
    assert [item["score"] for item in value["breakdown"]] == [30, 30]


def test_promotion_with_actual_commercialization_still_counts(settings, feasibility):
    settings.data.criteria.tasks = ["기술 사업화"]
    quote = "사업화 전략 수립과 시제품 제작, 홍보물 제작 지원"
    fit, _ = scoring.preference_scores(
        settings, feasibility, quote,
        task=dict(selected="기술 사업화", quote=quote, focus="사업화 전략", status="DIRECT"),
    )
    assert fit["breakdown"][1]["score"] == 40


def test_explanation_keeps_named_project_detailed_gap_and_staffing(settings, feasibility):
    feasibility.staffing.status = "UNKNOWN"
    feasibility.staffing.evidence = "전담인력 2명과 책임멘토 20명의 배치 여부가 미확인입니다."
    feasibility.technology.status = "PARTIAL"
    feasibility.technology.evidence = (
        "완료 실적은 제조 로그 분석을 보여주지만, "
        "로봇 SI 설계·설치·시운전 실적은 확인되지 않습니다."
    )
    feasibility.experience.status = "REGISTERED"
    feasibility.experience.evidence = (
        "반도체 OEE 시스템 구축 실적이 등록되어 있으나 로봇 자동화 구축 실적은 확인되지 않습니다."
    )
    result = scoring.scored_feasibility(settings, feasibility)
    assert "실제 투입할 인력" not in result.reason
    assert "책임멘토 20명" in result.reason and "최소 준비 기간" in result.reason
    assert "반도체 OEE" in result.reason and "설계·설치·시운전" in result.reason
    assert result.reason.count("실적은 확인되지 않습니다.") == 1
    assert result.score == 65
    assert "자동화 구축" in result.breakdown[2].description
    feasibility.experience.evidence = (
        "반도체 OEE 시스템 구축 실적이 등록되어 있으나 로봇 인증 실적은 확인되지 않습니다."
    )
    assert "로봇 인증" in scoring.scored_feasibility(settings, feasibility).reason
