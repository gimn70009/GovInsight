from types import SimpleNamespace

import pytest

from app.domains.analysis.proposals.drafting import _build_preparation_highlights, _requirement_kind
from app.domains.analysis.proposals.submission_context import preference_submission
from app.domains.analysis.proposals.submission_validation import validate_submission_documents
from tests.domains.analysis.proposals.test_submission_requirements import request
from tests.domains.analysis.proposals.test_submission_validation import candidate


@pytest.mark.parametrize("text", [
    "창업기간이 4년 미만인 경우 부가가치세과세표준증명 제출",
    "설립 후 2년 이내 기업은 재무제표 대신 납세증명서를 제출합니다.",
])
def test_document_alternatives_do_not_create_operating_age_qualifications(text):
    assert _requirement_kind(text) is None


def test_actual_age_requirement_is_retained():
    assert _requirement_kind("설립 후 5년 이상인 기업만 신청할 수 있습니다.") == "OPERATING_PERIOD"
    assert _requirement_kind(
        "설립 5년 이상 기업만 신청 가능하며 사업자등록증명을 제출합니다."
    ) == "OPERATING_PERIOD"


def test_bonus_list_does_not_turn_into_unconditional_submission_obligations():
    text = """□ 우대사항
가점을 신청하는 경우 아래 증빙서류를 제출해야 합니다.
제출서류
① 기술인증 확인서
② 수출기업 지정 확인서
□ 공통 제출서류
모든 신청기업은 사업계획서를 제출합니다.
"""
    req = request(text)
    items = [candidate(req, "기술인증 확인서", "① 기술인증 확인서"),
             candidate(req, "수출기업 지정 확인서", "② 수출기업 지정 확인서")]
    docs, _ = validate_submission_documents(items, req)
    assert len(docs) == 2
    assert all(d.requirement_level == "CONDITIONAL" for d in docs)
    assert all("가점" in d.applies_to for d in docs)
    preparation = SimpleNamespace(
        meeting_agenda=[], eligibility_checklist=[], submission_documents=docs,
        strategy=SimpleNamespace(critical_gaps=[]),
    )
    _build_preparation_highlights(preparation)
    assert preparation.strategy.critical_gaps == []
    assert not preference_submission("모든 신청기업은 사업계획서를 제출합니다.", text)


def test_duplicate_quotes_with_different_scope_are_not_assumed_optional():
    text = "□ 가점 증빙서류\n인증 확인서\n□ 공통 제출서류\n인증 확인서"
    assert not preference_submission("인증 확인서", text)


def test_mixed_project_type_and_preference_section_is_not_bonus_only():

    assert not preference_submission(
        "구매증빙 사진",
        "□ 제출서류\n◦ 선택 제출서류: 신청 과제유형 및 우대사항 확인 후 해당서류 제출\n"
        "구매증빙 사진",
    )
