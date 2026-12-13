import asyncio

import pytest

from app.domains.participation import focused, service
from app.domains.participation.language import KOREAN_PROSE_POLICY, has_ungrounded_hanja
from app.domains.participation.prompts import ECONOMY_REWRITE, REWRITE
from app.domains.participation.schemas import Draft, Statement
from app.domains.participation.validation import validate
from tests.domains.participation.test_focused import Fake, item, request, source


@pytest.mark.parametrize("text,quotes,expected", [
    ("國內 제조기업이 신청할 수 있습니다.", ["국내 제조기업이 신청할 수 있습니다."], True),
    ("신청기업은 技術 인력을 보유해야 합니다.", ["신청기업은 기술 인력을 보유해야 합니다."], True),
    ("AI·IoT 기술을 보유한 기업이 신청할 수 있습니다.", ["AI·IoT 기술 보유 기업"], False),
    ("東京 소재 기업이 신청할 수 있습니다.", ["東京 소재 기업"], False),
    ("京東 소재 기업이 신청할 수 있습니다.", ["東京 소재 기업"], True),
    ("東京 소재 기업이 신청할 수 있습니다.", ["東 소재 기업", "京 소재 기업"], True),
    ("𠀀 기술을 보유한 기업이 신청할 수 있습니다.", ["기술 보유 기업"], True),
    ("國內 제조기업이 신청할 수 있습니다.", ["국내 제조기업", "國內 제조기업"], False),
])
def test_source_bound_check_preserves_official_names(text, quotes, expected):
    assert has_ungrounded_hanja(text, quotes) is expected


def test_general_language_policy_is_used_without_notice_specific_examples():
    for prompt in (focused.PROMPT, REWRITE, ECONOMY_REWRITE):
        assert KOREAN_PROSE_POLICY in prompt
    assert "한글" in KOREAN_PROSE_POLICY and "원문 인용" in KOREAN_PROSE_POLICY
    assert "海外" not in KOREAN_PROSE_POLICY and "해외사업장" not in KOREAN_PROSE_POLICY


def test_new_hanja_is_marked_for_review_without_paid_retry_or_loss_of_evidence():
    quote = "국내 제조기업이 신청할 수 있습니다."
    text = "國內 제조기업이 신청할 수 있습니다."
    model = Fake([item("a", "BUSINESS_FORM", quote, text=text)])
    result = asyncio.run(service.rewrite(request(source("a", quote)), model))
    assert len(model.calls) == 1
    assert result.status == "PARTIAL"
    assert result.diagnostics["UNGROUNDED_HANJA"] == 1
    assert result.evidence_only_ids == ["a"]
    assert result.statements[0].review_required
    assert result.statements[0].text == text
    assert result.statements[0].supporting_quotes == [quote]


def test_source_hanja_in_a_name_remains_accepted_and_unchanged():
    quote = "東京 소재 제조기업이 신청할 수 있습니다."
    model = Fake([item("a", "BUSINESS_FORM", quote)])
    result = asyncio.run(service.rewrite(request(source("a", quote)), model))
    assert len(model.calls) == 1
    assert not result.statements[0].review_required
    assert result.statements[0].text == quote
    assert result.statements[0].supporting_quotes == [quote]
    assert "UNGROUNDED_HANJA" not in result.diagnostics


def test_detail_hanja_is_isolated_from_valid_main_condition():
    quote = "제조기업이 신청할 수 있습니다."
    detail_quote = "신청기업은 기술 인력을 보유해야 합니다."
    condition = item("a", "BUSINESS_FORM", quote)
    condition.details = [focused.ExtractedDetail(
        source_id="b", text="신청기업은 技術 인력을 보유해야 합니다.", quote=detail_quote,
    )]
    model = Fake([condition])
    result = asyncio.run(service.rewrite(request(
        source("a", quote), source("b", detail_quote),
    ), model))
    assert len(model.calls) == 1
    assert result.status == "PARTIAL"
    assert not result.statements[0].review_required
    assert result.statements[0].details[0].review_required
    assert result.statements[0].details[0].supporting_quotes == [detail_quote]
    assert result.diagnostics["UNGROUNDED_HANJA"] == 1
    assert "b" in result.evidence_only_ids


def test_legacy_validator_cannot_approve_ungrounded_hanja():
    quote = "국내 제조기업이 신청할 수 있습니다."
    statement = Statement(
        source_ids=["a"], criterion="BUSINESS_FORM", group_label="",
        text="國內 제조기업이 신청할 수 있습니다.",
        supporting_quotes=[quote], kind="ELIGIBILITY",
    )
    errors = validate(Draft(statements=[statement], unrecoverable_ids=[]),
                      request(source("a", quote)), [], 1)
    assert "ungrounded_hanja" in errors[0]
