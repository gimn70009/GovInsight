import json
from pathlib import Path

import pytest

from app.domains.participation import focused, grounding
from app.domains.participation.schemas import Criterion, RewriteRequest, Source

CASES = json.loads(
    (
        Path(__file__).resolve().parents[4] / "test-fixtures/participation-evidence-cases.json"
    ).read_text(encoding="utf-8")
)


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["name"])
def test_shared_evidence_cases(case):
    assert (
        grounding.rejection(
            case["text"], case["quote"], case["kind"], case["heading"], detail=case["detail"]
        )
        == case["reason"]
    )


def test_heading_only_sources_and_unknown_statements_are_not_conditions():
    heading = Source(id="s1", group_label="신청자격", excerpt="4-1. 신청자격\n")
    body = Source(id="s2", group_label="신청자격", excerpt="4-1. 신청자격\n중소기업만 신청 가능")
    req = RewriteRequest(
        sources=[heading, body],
        criteria=[Criterion(code=code, label=code, category="자격") for code in focused.CODES],
    )
    assert [s.id for s in focused.select_sources(req)] == ["s2"]
    item = focused.ExtractedCondition(
        source_id="s2", criterion="BUSINESS_FORM", kind="ELIGIBILITY",
        text="신청 자격의 구체적인 요건을 확인할 수 없습니다.", quote="L2",
    )
    result = focused.project(
        focused.Extraction(items=[item], unresolved_source_ids=[]), [body], req
    )
    assert result.status == "UNAVAILABLE" and not result.statements
    assert "s2" in result.evidence_only_ids
    assert result.diagnostics["UNCONFIRMED_CONDITION"] == 1


def test_oversized_flat_notice_retains_real_applicant_sections_and_skips_contents():
    sector = "1-2. 지원대상분야 □ (지원분야) 반도체, 디스플레이 □ (지원대상) 중소기업"
    applicant = "4-1. 신청자격 □ 주관기관 ① 1단계 지원 기업 ② 투자계약 체결 기업"
    body = (
        "목차 1-2. 지원대상분야 1-3. 지원규모 4-1. 신청자격 4-2. 기타사항 "
        f"{sector} 1-3. 지원규모 " + "사업 설명 " * 4000 + f"{applicant} 4-2. 기타사항 안내"
    )
    source = Source(id="s0", group_label="공고 본문", excerpt=body)
    req = RewriteRequest(
        sources=[source],
        criteria=[Criterion(code=code, label=code, category="자격") for code in focused.CODES],
    )
    assert len(body.encode()) > focused.MAX_SOURCE_BYTES
    selected, = focused.select_sources(req)
    assert selected.excerpt.splitlines() == [sector, "[다음 원문 구간]", applicant]
    for ref, expected in [("L1", sector), ("L3", applicant)]:
        quote = focused.reference_quote(ref, selected)
        assert focused.original_quote(quote, body) == expected
    assert not focused.original_quote(focused.reference_quote("L1-L3", selected), body)


def test_actual_project_rejects_wrong_row_and_retains_valid_parent_of_invalid_detail():
    source = Source(id="s1", group_label="신청자격", excerpt="대학이 신청 가능\n서약서 1부")
    req = RewriteRequest(
        sources=[source], criteria=[Criterion(code="BUSINESS_FORM", label="주체", category="자격")]
    )
    items = [
        focused.ExtractedCondition(
            source_id="s1",
            criterion="BUSINESS_FORM",
            kind="ELIGIBILITY",
            text="사업자등록증을 제출할 수 있어야 합니다.",
            quote="L2",
        ),
        focused.ExtractedCondition(
            source_id="s1",
            criterion="BUSINESS_FORM",
            kind="ELIGIBILITY",
            text="대학은 신청할 수 있습니다.",
            quote="L1",
            details=[
                focused.ExtractedDetail(
                    source_id="s1", text="사업자등록증으로 증명합니다.", quote="L2"
                )
            ],
        ),
    ]
    result = focused.project(
        focused.Extraction(items=items, unresolved_source_ids=[]), [source], req
    )
    assert len(result.statements) == 1 and result.statements[0].details == []
    assert result.diagnostics["DOCUMENT_QUOTE_MISMATCH"] == 1
    assert result.diagnostics["INVALID_DETAIL"] == 1


def test_referenced_criteria_keep_children_notes_and_alternatives_in_actual_input():
    excerpt = (
        "[별표 2] 기관 기준\n가. 시설\n교육시설 보유. 온라인 전용은 제외\n"
        "나. 인력\n강사 2명 또는 자격을 모두 갖춘 1명\n1) 영상 활용 시 강사를 두지 않을 수 있음"
    )
    source = Source(id="u1", group_label="[자격 참조 원문] 3. 신청요건", excerpt=excerpt)
    req = RewriteRequest(
        sources=[source],
        criteria=[Criterion(code=code, label=code, category="자격") for code in focused.CODES],
    )
    assert focused.select_sources(req)[0].excerpt == excerpt
