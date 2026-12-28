import pytest

from app.domains.analysis.schemas.request import AnalysisAttachmentRequest
from tests.domains.analysis.workflow import test_configured_scoring as scoring

settings = scoring.settings
feasibility = scoring.feasibility


@pytest.fixture
def employer(settings):
    criteria = settings.data.criteria
    criteria.business_types = ["인력·채용", "교육·훈련"]
    criteria.industries = ["반도체", "디스플레이"]
    criteria.roles = ["기술·서비스 공급기업"]
    criteria.goals = ["전문 인력 확보"]
    return settings


def direct(name, quote):
    return dict(selected=name, quote=quote, focus="", status="DIRECT")


@pytest.mark.parametrize("title, quote, benefit", [
    ("청년 고용 지원사업", "신규 채용 인건비 월 80만 원 지원", "인건비"),
    ("지역 인재 매칭 사업", "기업에 인력 매칭 제공", "인재 매칭"),
    ("기업 교육 지원", "재직자 교육비의 80% 환급", "교육·훈련비"),
])
def test_direct_support_without_industry(employer, feasibility, title, quote, benefit):
    text = f"지원 대상: 업종 무관 중소기업\n지원 내용: {quote}"
    fit, value = scoring.preference_scores(employer, feasibility, text, title=title)
    assert fit["score"] == 80
    assert fit["breakdown"][0]["label"] == "지원 목적"
    assert value["score"] == 30 and benefit in value["reason"]
    employer.data.criteria.roles.append("지원사업 수혜기업")
    fit, _ = scoring.preference_scores(employer, feasibility, text, title=title)
    assert fit["score"] == 100
    assert sum(item["maximum"] for item in fit["breakdown"]) == 100


def test_specialist_goal_requires_specific_hiring_support(employer, feasibility):
    text = "지원 대상: 중소기업\n전문인력 신규 채용 시 인건비 지원"
    _, value = scoring.preference_scores(employer, feasibility, text, title="채용 지원")
    assert [x["score"] for x in value["breakdown"]] == [30, 70]
    assert "전문 인력 확보" in value["reason"]


def test_operator_personnel_cost_is_conditional_and_settings_bound(employer, feasibility):
    quote = "창업기업 지원역량을 보유한 공공기관, 대학·연구기관, 민간기관 등 모든 유형의 기관"
    budget = "기관 ⏎ 운영비\t인건비\t지원사업 수행에 투입되는 전담인력 인건비 및 겸직인력 수당"
    kwargs = dict(
        title="지역 창업지원 멘토기관 모집공고",
        attachments=[AnalysisAttachmentRequest(
            attachment_id=1, file_name="사업계획서.hwpx", extracted_text=f"[표]\n{budget}\n[/표]"
        )],
        industry=dict(selected="반도체", status="RELATED", quote=quote),
        business_type=direct("인력·채용", "전담인력 신규채용 예정"),
        goal=direct("전문 인력 확보", "전담인력 신규채용 예정"),
    )
    text = f"{quote}\n전담인력 신규채용 예정\n참여기업에 재직자 교육비 지원"
    fit, value = scoring.preference_scores(employer, feasibility, text, **kwargs)
    assert fit["score"] == 20 and "반도체" not in fit["reason"]
    assert [x["score"] for x in value["breakdown"]] == [15, 0]
    assert "운영비" in value["reason"] and "전담인력" in value["breakdown"][0]["quote"]
    employer.data.criteria.business_types = ["교육·훈련"]
    fit, value = scoring.preference_scores(employer, feasibility, text, **kwargs)
    assert fit["score"] == value["score"] == 0


@pytest.mark.parametrize("title, quote", [
    ("전담기관 모집", "전담인력 2명 채용 예정"),
    ("운영기관 모집", "운영비 중 전담인력 인건비 계상 불가"),
    ("멘토기관 모집", "참여기업의 전담인력 인건비를 사업비로 지원"),
    ("창업 지원사업", "전담인력 신규 채용 필수"),
    ("청년 일자리 사업", "신규 채용 인건비를 지원하지 않습니다."),
    ("청년 일자리 사업", "전년도 지원 예시: 인건비 지원"),
    ("청년 일자리 사업", "구직자에게 고용장려금 지급"),
    ("기술개발 지원", "연구 참여인력의 인건비 지원"),
])
def test_no_workforce_credit_for_duties_or_exclusions(employer, feasibility, title, quote):
    fit, value = scoring.preference_scores(
        employer, feasibility, "업종 무관\n" + quote, title=title,
        business_type=direct("인력·채용", quote),
        goal=direct("전문 인력 확보", quote),
    )
    assert fit["score"] == value["score"] == 0


def test_industry_exclusion_and_promotion_still_limit_fit(employer, feasibility):
    text = "업종 무관\n반도체 제외\n디스플레이 제외\n신규 채용 인건비 지원"
    fit, _ = scoring.preference_scores(employer, feasibility, text, title="채용 지원")
    assert fit["score"] <= 40
    fit, _ = scoring.preference_scores(
        employer, feasibility, "업종 무관\n인력 매칭", title="채용 박람회", promotion_only=True
    )
    assert fit["score"] <= 40


def test_preference_needed_and_no_stacking(employer, feasibility):
    text = "지원 대상: 중소기업\n지원 분야: 반도체\n신규 채용 인건비 지원"
    fit, _ = scoring.preference_scores(employer, feasibility, text, title="채용 지원")
    assert fit["score"] == 80
    employer.data.criteria.business_types = ["교육·훈련"]
    fit, value = scoring.preference_scores(employer, feasibility, text, title="채용 지원")
    assert fit["score"] == 40 and value["score"] == 0
