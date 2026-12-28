import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from app.domains.analysis.schemas.business_type import BusinessTypeAssessment, BusinessTypeCode
from app.domains.analysis.schemas.request import AnalysisAttachmentRequest
from app.domains.analysis.schemas.result import Favorability, ProposalDocumentType
from app.domains.analysis.workflow.agent import LangChainAnalysisRunner
from app.domains.analysis.workflow.business_type import diagnose_business_type
from tests.domains.analysis.evidence.fakes import collect_all_evidence
from tests.domains.analysis.workflow.test_graph import analysis, document

TEXT = "유형1은 배출량 관리 시스템 구축을, 유형2는 제3자 검증 비용을 지원합니다."


def assessment(**updates):
    payload = dict(
        primaryType="ADOPTION",
        explanation="배출량 관리 시스템 도입을 지원합니다.",
        details=["유형2는 외부 검증 비용을 지원합니다."],
        sources=[dict(origin="NOTICE_BODY", attachmentName=None, excerpt=TEXT)],
    )
    payload.update(updates)
    return BusinessTypeAssessment.model_validate(payload)


@pytest.mark.parametrize("code", list(BusinessTypeCode))
def test_fixed_codes_serialize_for_backend(code):
    result = assessment(primaryType=code)
    assert result.model_dump(mode="json", by_alias=True)["primaryType"] == code.value


@pytest.mark.parametrize(("code", "text"), [
    ("EDUCATION", "생산 장비 직무교육을 제공합니다."),
    ("WORKFORCE", "고용유지 지원금을 제공합니다."),
    ("SURVEY", "정책연구와 현황 분석을 수행합니다."),
    ("ADVISORY", "경영 컨설팅을 지원합니다."),
    ("EXPORT", "수출상담회 참가비를 지원합니다."),
    ("IP", "특허 출원 비용을 지원합니다."),
    ("INVESTMENT", "투자자 매칭을 지원합니다."),
    ("STARTUP", "창업 보육 프로그램을 제공합니다."),
    ("TRANSFER", "기술이전을 지원합니다."),
    ("SAFETY", "작업환경 개선을 지원합니다."),
    ("ADOPTION", "공정자동화 구축을 지원합니다."),
])
def test_specific_activity_needs_matching_evidence(code, text):
    current = document().model_copy(update={"content_text": text})
    candidate = assessment(primaryType=code, sources=[dict(origin="NOTICE_BODY", excerpt=text)])
    assert diagnose_business_type(candidate, current).assessment is not None


def test_secondary_training_does_not_replace_primary_equipment():
    text = "부가 지원: 사용자 교육을 제공합니다. 핵심 지원: 생산설비 도입을 지원합니다."
    current = document().model_copy(update={"content_text": text})
    source = [dict(origin="NOTICE_BODY", excerpt=text)]
    training = assessment(primaryType="EDUCATION", sources=source)
    assert diagnose_business_type(training, current).assessment is None
    adoption = assessment(primaryType="ADOPTION", sources=source)
    assert diagnose_business_type(adoption, current).assessment is not None


@pytest.mark.parametrize(("selection", "expected"), [
    (dict(notice_kind="OPERATOR", primary_type="DATA", passage_id=1, explanation="데이터 공급"),
     BusinessTypeCode.DATA),
    (dict(notice_kind="SUPPORT", primary_type="FINANCE", passage_id=1, explanation="융자"), None),
    (dict(notice_kind="SUPPORT", primary_type="DATA", passage_id=90, explanation="공급"), None),
    (TimeoutError(), None),
])
def test_only_failed_type_is_repaired_once_using_original_text(selection, expected):
    runner = LangChainAnalysisRunner.__new__(LangChainAnalysisRunner)
    runner._settings = SimpleNamespace(max_text_chars=20_000, timeout_seconds=8, model_name="mock")
    runner._evidence_agent = SimpleNamespace(collect=collect_all_evidence)
    draft = analysis(Favorability.NOT_APPLICABLE).draft
    draft.comparison_summary.business_type = assessment()
    payload = draft.model_dump()
    payload["comparison_summary"]["notice_kind"] = "OPERATOR"
    runner._analysis_model = AsyncMock()
    runner._analysis_model.ainvoke.return_value = payload
    runner._type_model = AsyncMock()
    if isinstance(selection, Exception):
        runner._type_model.ainvoke.side_effect = selection
    else:
        runner._type_model.ainvoke.return_value = selection
    runner._assess_legal_risks = AsyncMock(return_value=draft.comparison_summary.legal_risks)
    text = "지원내용: 기업에 학습 데이터를 공급합니다."
    current = document().model_copy(update={
        "title": "데이터 공급 수행기관 모집", "content_text": text, "attachments": [],
    })
    result = asyncio.run(runner.analyze(current)).draft
    runner._analysis_model.ainvoke.assert_awaited_once()
    runner._type_model.ainvoke.assert_awaited_once()
    assert result.summary == draft.summary
    assert result.comparison_summary.purpose == draft.comparison_summary.purpose
    if expected:
        assert result.comparison_summary.business_type.primary_type == expected
        assert result.comparison_summary.business_type.sources[0].excerpt == text
        assert result.comparison_summary.business_type_review.notice_kind == "OPERATOR"
    else:
        assert result.comparison_summary.business_type is None
        assert result.comparison_summary.business_type_review.reason == "QUOTE_MISMATCH"


def test_unapproved_category_is_not_accepted():
    with pytest.raises(ValidationError):
        assessment(primaryType="창업지원")


def test_current_quote_survives_but_previous_or_fabricated_quote_does_not():
    current = document().model_copy(update={"content_text": TEXT})
    assert diagnose_business_type(assessment(), current).assessment is not None
    assert diagnose_business_type(assessment(), document("UPDATED_DOCUMENT")).assessment is None
    wrong = assessment(
        sources=[dict(origin="NOTICE_BODY", excerpt="원문에 없는 연구개발을 지원합니다.")]
    )
    assert diagnose_business_type(wrong, current).assessment is None


def test_attachment_name_must_be_unambiguous_and_exact():
    source = assessment(
        sources=[dict(origin="ATTACHMENT", attachmentName="공고.pdf", excerpt=TEXT)]
    )
    file = AnalysisAttachmentRequest(attachment_id=1, file_name="공고.pdf", extracted_text=TEXT)
    current = document().model_copy(update={"attachments": [file]})
    assert diagnose_business_type(source, current).assessment is not None
    assert (
        diagnose_business_type(
            source, current.model_copy(update={"attachments": [file, file]})
        ).assessment
        is None
    )
    renamed = file.model_copy(update={"file_name": "다른공고.pdf"})
    assert (
        diagnose_business_type(
            source, current.model_copy(update={"attachments": [renamed]})
        ).assessment
        is None
    )


def test_unique_excerpt_can_resolve_two_files_with_one_name():
    files = [
        AnalysisAttachmentRequest(attachment_id=i, file_name="공고.pdf", extracted_text=text)
        for i, text in enumerate([TEXT, "제출서류는 별지 서식을 확인하세요."], 1)
    ]
    current = document().model_copy(update={"attachments": files})
    candidate = assessment(
        sources=[dict(origin="ATTACHMENT", attachmentName="공고.pdf", excerpt=TEXT)]
    )
    assert diagnose_business_type(candidate, current).assessment is not None


def test_form_example_and_future_support_are_not_current_support():
    current = document().model_copy(update={"content_text": "별첨 1 사업계획서\n" + TEXT})
    assert diagnose_business_type(assessment(), current).assessment is None
    future = "향후 시스템 도입 지원으로 연계 가능합니다."
    value = assessment(sources=[dict(origin="NOTICE_BODY", excerpt=future)])
    assert (
        diagnose_business_type(
            value, document().model_copy(update={"content_text": future})
        ).assessment
        is None
    )


@pytest.mark.parametrize("grounded", [True, False])
def test_existing_analysis_call_stores_type_or_drops_invalid_quote_without_failing(grounded):
    runner = LangChainAnalysisRunner.__new__(LangChainAnalysisRunner)
    runner._settings = SimpleNamespace(max_text_chars=20_000, timeout_seconds=5, model_name="mock")
    runner._evidence_agent = SimpleNamespace(collect=collect_all_evidence)
    draft = analysis(Favorability.NOT_APPLICABLE).draft
    draft.comparison_summary.business_type = assessment()
    runner._analysis_model = AsyncMock()
    runner._analysis_model.ainvoke.return_value = draft.model_dump()
    runner._assess_legal_risks = AsyncMock(return_value=draft.comparison_summary.legal_risks)
    current = document().model_copy(update={"content_text": TEXT}) if grounded else document()
    result = asyncio.run(runner.analyze(current)).draft
    runner._analysis_model.ainvoke.assert_awaited_once()
    assert (
        "CERTIFICATION=시험·인증" in runner._analysis_model.ainvoke.call_args.args[0][0]["content"]
    )
    value = result.comparison_summary.model_dump(mode="json", by_alias=True)["businessType"]
    assert (value is not None) == grounded
    if grounded:
        assert value["primaryType"] == "ADOPTION"
        assert value["sources"][0]["excerpt"] == TEXT


def test_archive_examples_do_not_ground_classification():
    text = "[파일: 작성예시.pdf]\n" + TEXT + "\n[파일: 모집공고.pdf]\n입주 공간을 제공합니다."
    current = document().model_copy(update={"content_text": text})
    assert diagnose_business_type(assessment(), current).assessment is None
    valid = assessment(
        primaryType="SPACE", sources=[dict(origin="NOTICE_BODY", excerpt="입주 공간을 제공합니다.")]
    )
    assert diagnose_business_type(valid, current).assessment is not None


@pytest.mark.parametrize(
    "document_type",
    [ProposalDocumentType.GENERAL_NOTICE, ProposalDocumentType.REVIEW_REQUIRED,
     ProposalDocumentType.BUSINESS_NOTICE],
)
def test_null_business_type_preserves_the_separate_document_classification(document_type):
    runner = LangChainAnalysisRunner.__new__(LangChainAnalysisRunner)
    runner._settings = SimpleNamespace(max_text_chars=20_000, timeout_seconds=5, model_name="mock")
    runner._evidence_agent = SimpleNamespace(collect=collect_all_evidence)
    draft = analysis(Favorability.NOT_APPLICABLE).draft
    draft.comparison_summary.business_type = None
    draft.proposal.document_type = document_type
    runner._analysis_model = AsyncMock()
    runner._analysis_model.ainvoke.return_value = draft.model_dump()
    runner._assess_legal_risks = AsyncMock(return_value=draft.comparison_summary.legal_risks)
    current = document().model_copy(update={
        "title": "기관 지정 및 고시",
        "content_text": "소관 기관을 다음과 같이 지정하여 고시합니다.",
    })

    result = asyncio.run(runner.analyze(current)).draft

    runner._analysis_model.ainvoke.assert_awaited_once()
    assert result.comparison_summary.business_type is None
    assert result.proposal.document_type == document_type
