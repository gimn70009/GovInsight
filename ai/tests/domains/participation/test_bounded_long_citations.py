from app.domains.participation import citations, completeness, focused
from app.domains.participation.schemas import Criterion, RewriteRequest, Source


def test_referenced_long_table_row_retains_every_original_character():
    text = "신청자격\t" + "법령에 따라 설립된 법인만 신청할 수 있습니다. ⏎ " * 30
    source = Source(id="s", excerpt=text, group_label="신청자격")
    req = RewriteRequest(sources=[source], criteria=[
        Criterion(code="BUSINESS_FORM", label="주체", category="자격"),
    ])
    extraction = focused.Extraction(items=[focused.ExtractedCondition(
        source_id="s", criterion="BUSINESS_FORM", kind="ELIGIBILITY", quote="L1",
        text="법령에 따라 설립된 법인만 신청할 수 있습니다.",
    )], unresolved_source_ids=[])
    result = focused.project(extraction, [source], req)
    assert len(result.statements) == 1
    quotes = result.statements[0].supporting_quotes
    assert 1 < len(quotes) <= 4 and all(len(q) <= 600 and q in text for q in quotes)
    assert "".join(quotes) == text


def test_oversize_reference_is_rejected_without_partial_tail_loss():
    assert citations.stored_spans("L1", "신청자격\t" + "가" * 2400) == []
    assert citations.stored_spans("원문", "신청자격\t" + "가" * 700) == []


def test_alias_definition_is_not_a_second_missing_legal_requirement():
    quote = ("「국가를 당사자로 하는 계약에 관한 법률 시행령」 "
             "(이하 「국가계약법 시행령」이라 한다) 제12조 규정에 의한 자격을 갖춘 자")
    text = ("입찰자는 「국가를 당사자로 하는 계약에 관한 법률 시행령」 "
            "제12조의 자격을 갖춰야 합니다.")
    assert completeness.review_reason(text, [], [quote], "ELIGIBILITY") is None
