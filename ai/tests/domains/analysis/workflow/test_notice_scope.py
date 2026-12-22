from datetime import date, time

import pytest

from app.domains.analysis.schemas.request import AnalysisAttachmentRequest
from app.domains.analysis.workflow.application_schedule import (
    current_intake_tense,
    present_schedule,
    resolve_schedule,
)
from app.domains.analysis.workflow.notice_scope import current_sources
from app.domains.analysis.workflow.profile_checks import _compact, _reconcile_partner
from tests.domains.analysis.workflow import test_configured_scoring as scoring
from tests.domains.analysis.workflow.test_application_schedule import TODAY
from tests.domains.analysis.workflow.test_graph import document

settings = scoring.settings
feasibility = scoring.feasibility
applicant = scoring.applicant


@pytest.mark.parametrize("section", [
    "전년도 사업 안내", "□ 2025년 사업 기준", "향후 공동연구 과제", "1. 관련 사업",
    "[시트: 참고용 산업기술분류표]", "[파일: 조사서 작성 예시.hwp]", "2026년도 사업개요",
])
def test_reference_cannot_confirm_a_model_quote_or_supply_local_matches(
    section, settings, feasibility
):
    settings.data.criteria.industries = ["반도체"]
    settings.data.criteria.tasks = ["데이터 분석"]
    settings.data.criteria.roles = ["주관 연구기관"]
    source = "국내기업은 수요조사서를 제출합니다.\n" + section + (
        "\n지원 분야: 반도체\n수요조사 대상 기술: 데이터 분석\n주관 연구기관 모집"
    )
    fit, _ = scoring.preference_scores(
        settings, feasibility, source, title="2027년 공동연구 기술 수요조사",
        industry=dict(selected="반도체", quote="지원 분야: 반도체", status="DIRECT"),
        task=dict(selected="데이터 분석", quote="수요조사 대상 기술: 데이터 분석",
                  status="DIRECT", focus="데이터 분석"),
        role=dict(selected="주관 연구기관", quote="주관 연구기관 모집",
                  status="DIRECT", focus="주관 연구기관"),
    )
    assert [part["score"] for part in fit["breakdown"]] == [0, 0, 0]
    assert "기술 수요조사 제안기업" in fit["reason"]


def test_resume_at_current_section_and_next_real_worksheet(settings, feasibility):
    settings.data.criteria.industries = ["반도체"]
    settings.data.criteria.tasks = ["데이터 분석"]
    settings.data.criteria.roles = ["기술 수요조사 제안기업"]
    attachment = AnalysisAttachmentRequest(
        attachment_id=1, file_name="자료.zip",
        extracted_text="[파일: 작성예시.xlsx]\n[시트: 안내]\n누락될 예시\n"
        "[파일: 공고.xlsx]\n[시트: 기술분류표]\n참고 목록\n"
        "[시트: 조사 안내]\n수요조사 대상 기술: 데이터 분석",
    )
    source = "전년도 공고\n지원 분야: 금융\n□ 이번 수요조사\n지원 분야: 반도체\n수요조사서 제출"
    fit, _ = scoring.preference_scores(settings, feasibility, source, title="기술 수요조사",
                                       attachments=[attachment])
    assert [part["score"] for part in fit["breakdown"]] == [40, 40, 20]


def test_result_notice_does_not_recruit_original_applicants(settings, feasibility):
    settings.data.criteria.industries = ["조선"]
    fit, value = scoring.preference_scores(
        settings, feasibility,
        "지원 분야: 조선\n공급기업 모집\n이의신청 기한은 2027년 1월 3일입니다.",
        title="실증 지원사업 선정 결과 및 이의신청 안내",
        industry=dict(selected="조선", quote="지원 분야: 조선", status="DIRECT"),
    )
    assert fit["score"] == value["score"] == 0


def test_survey_later_partner_does_not_cost_points(applicant, feasibility):
    doc, draft = applicant
    doc.title = "공동연구 기술 수요조사"
    doc.content_text = "수요조사서 제안 자격은 국내기업입니다.\n향후 과제는 공동 참여기관 필수"
    draft.comparison_summary.required_partner = (
        "이번 수요조사에는 공동 참여기관이 필수로 요구되지 않습니다. 향후 공동연구는 필수입니다."
    )
    prep = feasibility.prerequisites
    prep.status = prep.partner = "UNKNOWN"
    prep.evidence = (
        "이번 수요조사는 별도 공동기관 구성을 신청 요건으로 두지 않지만, "
        "향후 과제의 해외 협력기관 확보 여부는 확인되지 않습니다."
    )
    _reconcile_partner(draft, feasibility, [_compact(s) for s in current_sources(doc)])
    assert (prep.partner, prep.status) == ("NOT_REQUIRED", "CONFIRMED")


@pytest.mark.parametrize("extra", ["", " 사업계획서 준비 여부가 확인되지 않습니다."])
def test_optional_group_leaves_independent_documents(applicant, feasibility, extra):
    _, draft = applicant
    draft.comparison_summary.required_partner = "공동 참여기관은 필수가 아닙니다."
    prep = feasibility.prerequisites
    prep.status = prep.partner = "UNKNOWN"
    prep.evidence = (
        "신청기관은 타 기관과 컨소시엄을 구성할 수 있으나 필수 참여 조건은 아닙니다. "
        "신청기관과 협력기관 모두 각 기관 유형별 신청 자격을 충족해야 합니다." + extra
    )
    assert _reconcile_partner(draft, feasibility, ["타기관과협력하여사업신청가능"])
    assert prep.partner == "NOT_REQUIRED"
    assert prep.status == ("UNKNOWN" if extra else "CONFIRMED")
    if extra:
        assert prep.evidence == extra.strip()


TABLE = (
    "[표]\n구분\t신청 대상\t연구책임자 신청기간\t주관기관 승인기간\n"
    "가\t중소기업\t2026.11.1 ~ 2026.11.30\t2026.12.01\n"
    "나\t중견기업\t2026.12.1 ~ 2027.1.11 18:00\t2027.1.12\n"
    "다\t중소기업\t2027.1.12 09:00 ~ 2027.2.11 18:00\t2027.2.12\n"
    "라\t중소기업\t2027.1.12 09:00 ~ 2027.2.16 18:00\t2027.2.17\n[/표]"
)


def test_nearest_applicant_deadline_with_compatible_company_and_no_approval(settings):
    settings.data.company.type = "SME"
    doc = document()
    doc.evaluation_settings = settings
    doc.content_text = TABLE
    field = "다 신청은 2027년 2월 11일, 라 신청은 2027년 2월 16일 마감입니다."
    sc = resolve_schedule(doc, field, "", TODAY)
    assert (sc.start, sc.opening) == (date(2027, 1, 12), time(9))
    assert (sc.end, sc.closing) == (date(2027, 2, 11), time(18))
    assert "다 중소기업" in sc.notice and sc.status == "UPCOMING"
    assert "track" not in sc.model_dump(by_alias=True)
    assert "2월 16일" in present_schedule(field, sc)
    assert resolve_schedule(doc, field, "", date(2027, 2, 12)).end == date(2027, 2, 16)


def test_conflicting_same_application_does_not_defer_to_generated_summary():
    doc = document()
    doc.content_text = TABLE.replace("라\t", "다\t")
    assert resolve_schedule(doc, "신청은 2027년 2월 11일까지입니다.", "", TODAY).status == "UNKNOWN"


def test_named_lines_retain_second_precision_and_skip_approval():
    doc = document()
    doc.content_text = (
        "기초연구 신청기한은 2027년 1월 12일 23:59:59까지입니다.\n"
        "신진연구 신청기한은 2027년 1월 15일 18시까지입니다.\n"
        "기관 승인 신청기한은 2027년 1월 10일까지입니다."
    )
    sc = resolve_schedule(doc, "", "", TODAY)
    assert sc.track == "기초연구" and sc.closing == time(23, 59, 59)
    assert "23시 59분 59초" in sc.notice


def test_tense_only_for_applicable_window():
    doc = document()
    doc.content_text = "신청기간 2026년 12월 17일부터 12월 28일까지"
    sc = resolve_schedule(doc, "", "", TODAY)
    sentence = "2026년 12월 17일부터 12월 28일까지 신청해야 했습니다."
    assert present_schedule(sentence, sc).endswith("신청해야 합니다.")
    for previous in (
        "2025년 12월 28일까지 신청해야 했습니다.", "12월 28일까지 승인 신청해야 했습니다."
    ):
        assert current_intake_tense(previous, sc) == previous


def test_explanation_keeps_distinct_requirements_and_most_specific_project(settings, feasibility):
    feasibility.eligibility.evidence = "중소기업 2개사 이상 컨소시엄 여부는 판단할 자료가 없습니다."
    prep = feasibility.prerequisites
    prep.status = "UNKNOWN"
    prep.evidence = "자동제출 동의 및 컨소시엄 구성 여부가 확인되지 않습니다."
    feasibility.technology.evidence = "철강 AI 예측 분석 및 반도체 장비 자동화 실적이 있습니다."
    feasibility.experience.evidence = (
        "철강 AI 예측 분석 및 반도체 장비 OEE 자동화 실적이 등록되어 있습니다."
    )
    result = scoring.scored_feasibility(settings, feasibility)
    assert result.reason.count("컨소시엄") == result.reason.count("철강") == 1
    assert "자동제출 동의 여부" in result.reason and "OEE" in result.reason
    assert len(result.breakdown) == 5


def test_distinct_project_values_are_preserved(settings, feasibility):
    feasibility.technology.evidence = "반도체 AI 검사 장비 5대 납품 실적이 있습니다."
    feasibility.experience.evidence = "반도체 AI 검사 장비 8대 납품 실적이 있습니다."
    reason = scoring.scored_feasibility(settings, feasibility).reason
    assert "5대" in reason and "8대" in reason


@pytest.mark.parametrize(("quote", "score"), [
    ("기존 입주기업을 대상으로 사업화 자금을 지원합니다.", 0),
    ("지원 내용은 신규 입주기업 모집 및 사무 공간 제공입니다.", 30),
])
def test_existing_tenants_and_new_office_space(settings, feasibility, quote, score):
    settings.data.criteria.business_types = ["시설·입주"]
    _, value = scoring.preference_scores(
        settings, feasibility, quote,
        business_type=dict(selected="시설·입주", quote=quote, status="DIRECT", focus="입주기업"),
    )
    assert value["breakdown"][0]["score"] == score


def test_same_eligibility_gap_does_not_obscure_an_independent_appeal_step(settings, feasibility):
    feasibility.eligibility.evidence = "이의신청 대상자 여부를 확인하지 못했습니다."
    prep = feasibility.prerequisites
    prep.status = "UNKNOWN"
    prep.evidence = (
        "회사가 이의신청 대상자인지 확인되지 않아 별도 절차 적용 여부를 판단할 수 없습니다."
    )
    assert scoring.scored_feasibility(settings, feasibility).reason.count("이의신청") == 1
    prep.evidence = "이의신청 사유서 제출 여부가 확인되지 않습니다."
    assert "사유서" in scoring.scored_feasibility(settings, feasibility).reason
