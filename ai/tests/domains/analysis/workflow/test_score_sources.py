from datetime import date, time

import pytest

from app.domains.analysis.schemas.request import AnalysisAttachmentRequest
from app.domains.analysis.workflow.application_schedule import resolve_schedule
from app.domains.analysis.workflow.notice_scope import current_sources
from tests.domains.analysis.workflow import test_configured_scoring as scoring
from tests.domains.analysis.workflow.test_application_schedule import TODAY
from tests.domains.analysis.workflow.test_graph import document
from tests.domains.analysis.workflow.test_score_inputs import direct, notice

settings = scoring.settings
feasibility = scoring.feasibility


def test_secondary_table_is_not_an_application_even_if_model_labeled_both_as_application():
    doc = document()
    main = "신청기간 : 2026.12.18 ~ 2027.1.11 16:00까지"
    secondary = "신청기간\t‘27. 1. 4.(월) ~ ’27. 1. 18.(월), 15:00까지"
    doc.content_text = "연구개발과제 신청\n□ " + main
    doc.attachments = [AnalysisAttachmentRequest(
        attachment_id=1, file_name="사업공고.hwp",
        extracted_text="투자심사를 위한 자료 제출 필요\n[표]\n구분\t주요 내용\n" + secondary,
    )]
    facts = notice(dates=[dict(step="APPLICATION", quote=q) for q in [main, secondary]])
    field = "과제 신청은 2027년 1월 11일 16시까지입니다. 투자심사 신청은 2027년 1월 18일까지입니다."
    result = resolve_schedule(doc, field, "", TODAY, scoring=True, notice=facts)
    assert (result.end, result.closing) == (date(2027, 1, 11), time(16))
    doc.attachments[0].extracted_text = "[표]\n구분\t주요 내용\n" + secondary
    assert not resolve_schedule(doc, field, "", TODAY, scoring=True, notice=facts).end


def test_unrelated_preliminary_note_does_not_hide_an_intake():
    doc = document()
    intake = "접수기간 2027.1.5 ~ 2027.1.12"
    doc.content_text = f"□ 사전신청 불필요\n□ {intake}"
    facts = notice(dates=[dict(step="APPLICATION", quote=intake)])
    result = resolve_schedule(doc, "", "", TODAY, scoring=True, notice=facts)
    assert result.end == date(2027, 1, 12)


def test_short_dates_in_preliminary_and_main_windows():
    doc = document()
    early = "(접수기간) ’27. 1. 4.(월) ~ 1. 8.(금), 15:00:00까지"
    main = "(접수기간) ’27. 1. 18.(월) ~ 1. 22.(금), 15:00:00 까지"
    doc.content_text = f"□ 사전수요 제출 ㅇ {early}\n□ 본 신청 ㅇ {main}"
    facts = notice(dates=[
        dict(step="SURVEY", quote=early), dict(step="APPLICATION", quote=main),
    ])
    result = resolve_schedule(doc, "", "", TODAY, scoring=True, notice=facts)
    assert (result.start, result.end, result.closing) == (
        date(2027, 1, 18), date(2027, 1, 22), time(15)
    )


def test_survey_with_forecast_for_future_call():
    doc = document()
    intake = "접수기간 : 2026.12.21.(월) ~ 2027.1.25.(월)까지 (한국표준시)"
    doc.content_text = intake + "\n사업공고 : ’27년 2월"
    facts = notice(action="SURVEY", dates=[
        dict(step="SURVEY", quote=intake), dict(step="APPLICATION", quote="사업공고 : ’27년 2월"),
    ])
    field = "수요조사서 접수는 2027년 1월 25일까지입니다. 신규 과제 공고는 2027년 2월 예정입니다."
    result = resolve_schedule(doc, field, "", TODAY, scoring=True, notice=facts)
    assert result.end == date(2027, 1, 25) and result.closing is None


@pytest.mark.parametrize("name", [
    "(서식01) 연구개발계획서(R&D선정평가용).hwp", "[붙임2] 관련 법규.hwpx",
    "개인정보 제공 동의서.hwp", "사업계획서 양식.docx", "작성요령.pdf",
])
def test_forms_and_laws_do_not_award_preference_points(name, settings, feasibility):
    settings.data.criteria.tasks = ["데이터 분석"]
    settings.data.criteria.business_types = ["판로·수출"]
    settings.data.criteria.goals = ["신규 고객 확보"]
    task = "수행 과업: 데이터 분석"
    benefit = "지원 내용: 해외 판로개척 지원 및 바이어 매칭"
    attachment = AnalysisAttachmentRequest(
        attachment_id=1, file_name=name, extracted_text=task + "\n" + benefit,
    )
    fit, value = scoring.preference_scores(
        settings, feasibility, "신청 안내", attachments=[attachment], notice=notice(),
        task=direct("데이터 분석", task), business_type=direct("판로·수출", benefit),
        goal=direct("신규 고객 확보", benefit),
    )
    assert fit["breakdown"][1]["score"] == value["score"] == 0


def test_mixed_archive_retains_independent_scope_and_keeps_other_consumers_intact():
    doc = document()
    doc.content_text = "제2조(정의) 이 법에서 사용하는 용어의 뜻은 다음과 같다."
    doc.attachments = [AnalysisAttachmentRequest(
        attachment_id=1, file_name="신청서식모음.zip",
        extracted_text="[파일: 참고/[붙임2] 관련 법규.hwpx]\n연구개발의 정의\n"
        "[파일: (서식08) 동의서.hwp]\n[시트: 안내]\n사업명 기술 사업화\n"
        "[파일: [별첨1] 과업지시서.pdf]\n수행 과업: 데이터 분석\n"
        "사업명\t기술 사업화\t연구개발과제번호\n연구개발과제 특성 반영 지표\t수출지원\n"
        "중소기업기본법에 따른 중소기업에 시제품 제작 지원",
    )]
    assert current_sources(doc, preferences=True) == [
        "수행 과업: 데이터 분석", "중소기업기본법에 따른 중소기업에 시제품 제작 지원",
    ]
    assert "사업명 기술 사업화" in "\n".join(current_sources(doc))


def test_application_portal_does_not_replace_an_actual_task(settings, feasibility):
    settings.data.criteria.tasks = ["기술 연구개발"]
    portal = "신청절차: 산업기술R&D정보포털에서 신청"
    work = "주관연구개발기관은 연구개발을 수행합니다."
    fit, _ = scoring.preference_scores(
        settings, feasibility, portal, title="산업 연구개발 지원",
        task=direct("기술 연구개발", portal), notice=notice(),
    )
    assert fit["breakdown"][1]["score"] == 0
    fit, _ = scoring.preference_scores(
        settings, feasibility, portal + "\n" + work, title="산업 연구개발 지원",
        task=direct("기술 연구개발", work), notice=notice(),
    )
    assert fit["breakdown"][1]["quote"] == work


@pytest.mark.parametrize("label,points", [("기관 운영비", 15), ("운영비 예시", 0)])
def test_operator_budget_is_separate_from_example_tasks(settings, feasibility, label, points):
    settings.data.criteria.business_types = ["인력·채용"]
    settings.data.criteria.tasks = ["데이터 분석"]
    settings.data.criteria.goals = ["전문 인력 확보"]
    text = "수행 과업: 데이터 분석"
    plan = AnalysisAttachmentRequest(
        attachment_id=1, file_name="운영기관 사업계획서(양식).hwpx",
        extracted_text=f"{text}\n[표]\n{label}\t인건비\t전담인력 인건비 및 수당\n[/표]",
    )
    fit, value = scoring.preference_scores(
        settings, feasibility, "민간기관 모집", attachments=[plan], title="지역 멘토기관 모집",
        task=direct("데이터 분석", text),
    )
    assert value["score"] == points
    assert all("데이터 분석" not in part["quote"] for part in fit["breakdown"])
