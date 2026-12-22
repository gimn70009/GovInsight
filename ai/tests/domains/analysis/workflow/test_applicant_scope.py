import pytest

from app.domains.analysis.schemas.feasibility import ConfiguredOpportunityAssessment
from app.domains.analysis.workflow.preference_evidence import search_preferences
from app.domains.analysis.workflow.role_scoring import align_technology
from tests.domains.analysis.workflow import test_configured_scoring as scoring
from tests.domains.analysis.workflow.test_graph import document

settings = scoring.settings
feasibility = scoring.feasibility


def direct(selected, quote):
    return dict(selected=selected, focus="", quote=quote, status="DIRECT")


@pytest.mark.parametrize(
    "title",
    [
        "제조 창업 활성화 지원사업 주관기관 모집 공고",
        "지역 기술이전 운영기관 선정",
        "중소기업 멘토기관 공모",
    ],
)
def test_operator_cannot_claim_recipient_benefits(settings, feasibility, title):
    settings.data.criteria.tasks = ["시제품 제작"]
    settings.data.criteria.roles += ["주관 연구기관", "지원사업 수혜기업"]
    quote = "시험·분석, 인증지원, 시제품 제작 등 기업 지원"
    text = f"지원 산업: 반도체\n{quote}\n지원내용: 참여기업에 현장 실증 기회 제공\n수혜기업 모집"
    fit, value = scoring.preference_scores(
        settings,
        feasibility,
        text,
        title=title,
        role=direct("지원사업 수혜기업", "수혜기업 모집"),
        task=direct("시제품 제작", quote),
        business_type=direct("사업화·제품화", quote),
        goal=direct("실증 레퍼런스", quote),
    )
    assert [item["score"] for item in fit["breakdown"]] == [40, 0, 0]
    assert value["score"] == 0
    assert "참여기업" in value["reason"]


def test_operator_keeps_its_own_explicit_work_and_award(settings, feasibility):
    text = (
        "운영기관 수행업무: 공정 최적화 시스템 구축\n"
        "참여기업에 시제품 제작 지원\n"
        "운영기관에 현장 실증 기회 제공"
    )
    fit, value = scoring.preference_scores(
        settings,
        feasibility,
        text,
        title="기술지원사업 운영기관 모집",
        goal=direct("실증 레퍼런스", "운영기관에 현장 실증 기회 제공"),
    )
    assert fit["breakdown"][1]["score"] == 40
    assert value["breakdown"][1]["score"] == 70


def test_research_lead_is_not_a_program_operator(settings, feasibility):
    settings.data.criteria.roles = ["주관 연구기관"]
    text = "신청 대상: 주관기관 모집\n지원내용: 연구개발비 지원"
    fit, value = scoring.preference_scores(
        settings, feasibility, text, title="신규 기술개발 과제 주관기관 모집"
    )
    assert fit["breakdown"][2]["score"] == 20
    assert value["breakdown"][1]["score"] == 70


ROBOT = (
    "지원대상: 도입기업-공급기업 컨소시엄\n"
    "◦ (공급기업) 로봇자동화시스템 솔루션 보유기업(로봇 SI기업)으로서 공급기업 Pool에 등록된 기업\n"
    "지원 내용\n[표]\n로봇 엔지니어링 컨설팅\t시스템 구축을 위한 기술 컨설팅 지원\n"
    "설치 지원\tAI를 활용한 공정 최적화 로봇시스템 구축 지원\n[/표]\n"
    "수탁기관 한국기술원 로봇 도입을 위한 엔지니어링 컨설팅 지원"
)


@pytest.mark.parametrize(
    ("status", "expected"), [("COMPLETED", 40), ("IN_PROGRESS", 20), ("PLANNED", 20)]
)
def test_supplier_must_deliver_system_not_advisory_service(settings, feasibility, status, expected):
    settings.data.criteria.tasks = ["기술 컨설팅", "공정 최적화"]
    settings.data.company.projects[0].title = "로봇 자동화 시스템 구축"
    settings.data.company.projects[0].status = status
    fit, _ = scoring.preference_scores(
        settings,
        feasibility,
        ROBOT,
        title="로봇활용 제조혁신 지원사업 공고",
        task=direct("기술 컨설팅", "시스템 구축을 위한 기술 컨설팅 지원"),
    )
    task = fit["breakdown"][1]
    assert task["score"] == expected
    assert "공정 최적화" in task["quote"]
    assert "명부" in fit["reason"]
    assert "컨설팅" not in fit["reason"]


def test_external_consulting_alone_is_not_a_supplier_task(settings, feasibility):
    settings.data.criteria.tasks = ["기술 컨설팅"]
    fit, _ = scoring.preference_scores(
        settings,
        feasibility,
        ROBOT,
        task=direct("기술 컨설팅", "시스템 구축을 위한 기술 컨설팅 지원"),
    )
    assert fit["breakdown"][1]["score"] == 0


def test_adopter_does_not_need_supplier_registration(settings, feasibility):
    settings.data.criteria.roles = ["기술 도입·수요기업"]
    fit, _ = scoring.preference_scores(settings, feasibility, ROBOT)
    assert fit["breakdown"][1]["score"] == 40
    assert "명부" not in fit["reason"]


def test_required_specialism_is_checked_against_company_not_preferences(settings, feasibility):
    settings.data.company.technologies = ["공정 최적화"]
    text = "공급기업은 물류 SI기업이어야 합니다.\n과업 범위: 공정 최적화"
    doc = document().model_copy(update={"content_text": text, "evaluation_settings": settings})
    empty = dict(selected="", quote="", status="NONE", focus="")
    facts = ConfiguredOpportunityAssessment(
        industry=empty,
        task=empty,
        role=direct("기술·서비스 공급기업", text.splitlines()[0]),
        goal=empty,
        business_type=empty,
        promotion_only=False,
        feasibility=feasibility,
        urgency=dict(score=10, reason="마감일이 정해지지 않았습니다."),
    )
    checked = align_technology(settings, facts, search_preferences(doc))
    assert checked.technology.status == "PARTIAL"
    assert "물류" in checked.technology.evidence
    assert feasibility.technology.status == "DIRECT"


def test_ordinary_installation_keeps_its_scope(settings, feasibility):
    settings.data.criteria.tasks = ["데이터 수집"]
    text = (
        "지원대상: 도입기업-공급기업 컨소시엄\n"
        "지원 내용: 센서·데이터 수집장치 추가 설치 등 설비 성능 개선 지원\n"
        "설비 구축부터 시운전까지 전 과정 수행\n"
        "우대사항: 공급기업은 로봇 SI기업이면 가점"
    )
    fit, _ = scoring.preference_scores(settings, feasibility, text)
    assert fit["breakdown"][1]["score"] == 40


@pytest.mark.parametrize(
    "role, expected",
    [
        ("기술·서비스 공급기업", 0),
        ("기술 도입·수요기업", 70),
    ],
)
def test_exclusive_client_award_is_scoped_to_the_applicant(settings, feasibility, role, expected):
    settings.data.criteria.roles = [role]
    settings.data.criteria.goals = ["실증 레퍼런스"]
    quote = "지원내용: 도입기업에만 현장 실증 기회 제공"
    text = f"지원대상: 도입기업-공급기업 컨소시엄\n{quote}"
    _, value = scoring.preference_scores(
        settings,
        feasibility,
        text,
        goal=direct("실증 레퍼런스", quote),
    )
    assert value["breakdown"][1]["score"] == expected


def test_operator_named_in_body_and_industry_from_notice_not_blank_form(settings, feasibility):
    quote = "지원내용: 참여기업에 현장 실증 기회 제공"
    text = (
        "모집 대상: 운영기관\n지원분야 □ 반도체·전자\n"
        "특화 지원 분야(안)\n[표]\n중부권\t디스플레이·반도체\n[/표]\n" + quote
    )
    fit, value = scoring.preference_scores(
        settings,
        feasibility,
        text,
        title="제조기업 육성사업 공고",
        industry=direct("반도체", "지원분야 □ 반도체·전자"),
        goal=direct("실증 레퍼런스", quote),
    )
    assert "중부권" in fit["breakdown"][0]["quote"]
    assert "운영기관" in fit["reason"]
    assert value["score"] == 0


def test_supplier_has_only_an_indirect_field_reference(settings, feasibility):
    text = ROBOT + "\n수행기업 도입기업·공급기업 - 컨소시엄 구성, 로봇 자동화 시스템 구축"
    settings.data.criteria.goals = ["실증 레퍼런스"]
    _, value = scoring.preference_scores(settings, feasibility, text)
    assert value["breakdown"][1]["score"] == 30
    assert "현장 적용 실적" in value["reason"]


@pytest.mark.parametrize("status", ["NONE", "RELATED", "DIRECT"])
def test_equipment_alone_is_not_commercialization(settings, feasibility, status):
    quote = (
        "생산설비 디지털화 및 제조데이터 확보를 위한 신규 자동화 설비 구축과 기존 설비 고도화 지원"
    )
    match = dict(direct("사업화·제품화", quote), status=status)
    text = "지원대상: 도입기업-공급기업 컨소시엄\n" + quote + "\n시운전 및 성과검증"
    for title in ["공정자동화 구축 지원사업 공고", "공정자동화 구축 지원사업 수정 공고"]:
        _, value = scoring.preference_scores(
            settings, feasibility, text, title=title, business_type=match
        )
        assert [i["score"] for i in value["breakdown"]] == [0, 30]
    settings.data.criteria.business_types.append("설비·시스템 도입")
    _, value = scoring.preference_scores(settings, feasibility, text, business_type=match)
    assert value["breakdown"][0]["score"] == 30


def test_separate_commercialization_support_still_counts(settings, feasibility):
    text = "지원내용: 설비 구축 지원\n지원내용: 제품 사업화 자금 지원"
    _, value = scoring.preference_scores(settings, feasibility, text)
    assert value["breakdown"][0]["score"] == 30


def test_unverified_mentoring_capability_is_not_proven_by_unrelated_software(settings, feasibility):
    from types import SimpleNamespace

    from app.domains.analysis.schemas.feasibility import WorkMatch

    course = "기초·심화 등 수준별 교육 프로그램"
    settings.data.criteria.tasks = ["기술 교육"]
    doc = document().model_copy(
        update={
            "evaluation_settings": settings,
            "title": "창업 멘토기관 모집",
            "content_text": "멘토기관 수행업무: " + course,
        }
    )
    feasibility.technology.status = "PARTIAL"
    feasibility.technology.evidence = "AI 역량은 있으나 보육 운영 역량은 확인되지 않습니다."
    facts = SimpleNamespace(feasibility=feasibility, task=WorkMatch(**direct("기술 교육", course)))
    checked = align_technology(settings, facts, search_preferences(doc))
    assert checked.technology.status == "UNKNOWN"
    assert feasibility.technology.status == "PARTIAL"


@pytest.mark.parametrize(
    "course, expected",
    [
        ("기초·심화 등 수준별 교육 프로그램", 0),
        ("분야별 멘토링 및 창업 교육", 0),
        ("AI 활용 교육과 데이터 분석 실습", 20),
        ("생산 설비 운용 실습", 20),
        ("직무별 기술 교육", 40),
    ],
)
def test_technical_training_needs_a_topic(settings, feasibility, course, expected):
    settings.data.criteria.tasks = ["기술 교육"]
    fit, _ = scoring.preference_scores(
        settings,
        feasibility,
        "멘토기관 수행업무: " + course,
        title="도전자 지원 멘토기관 모집",
        task=dict(direct("기술 교육", course), status="RELATED"),
    )
    assert fit["breakdown"][1]["score"] == expected
    if not expected:
        assert "기술 교육" in fit["reason"] and "일부 겹칩니다" not in fit["reason"]
