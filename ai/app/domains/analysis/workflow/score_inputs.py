"""Resolve score inputs separately from the submission and eligibility workflows."""

import re

from app.domains.analysis.schemas.feasibility import (
    FeasibilityEvidence,
    NoticeFacts,
    PrerequisiteEvidence,
)
from app.domains.analysis.workflow.profile_checks import (
    _OPTIONAL,
    _PERMITTED,
    _REQUIRED,
    _compact,
)

_INDEPENDENT = re.compile(
    r"(?:필수제출(?:서류|자료)|제출필수|필수(?:사전등록|동의)|"
    r"(?P<form>(?:사업|연구개발|수행)?계획서|동의서|확약서|증명서|견적서|등록증|제안서)"
    r"(?:를|을)?(?:제출|첨부))"
)
_SURVEY = re.compile(r"수요조사서(?:제출|접수|제안)|수요조사(?:참여|제안)자격")
_SELECTABLE = re.compile(r"단독(?:으로)?(?:신청|참여)(?:이|도)?가능")


def _cited(quote: str, sources: list[str]) -> bool:
    key = _compact(quote)
    return len(key) >= 4 and any(key in source for source in sources)


def score_preparation(
    checked: FeasibilityEvidence,
    original: PrerequisiteEvidence,
    notice: NoticeFacts,
    excerpts: list[str],
) -> FeasibilityEvidence:
    """The eligibility check owns its own result. Only score a separate copy here."""
    result = checked.model_copy(deep=True)
    prep = result.prerequisites = original.model_copy(deep=True)
    sources = [_compact(s) for s in excerpts]
    quoted = _cited(notice.partner_quote, sources)
    mandatory = any(_REQUIRED.search(s) for s in sources)
    optional = any(_OPTIONAL.search(s) or _SELECTABLE.search(s) for s in sources)
    permitted = quoted and _PERMITTED.search(_compact(notice.partner_quote))
    survey = notice.action == "SURVEY" and any(_SURVEY.search(s) for s in sources)
    if mandatory or (notice.partnership == "REQUIRED" and quoted):
        if prep.partner == "NOT_REQUIRED":
            prep.partner = "UNKNOWN"
    elif optional or (notice.partnership == "OPTIONAL" and permitted) or (
        notice.partnership == "NOT_STATED" and survey
    ):
        prep.partner = "NOT_REQUIRED"

    # An independent requirement survives even when a consortium is optional.
    separate = _cited(notice.preparation_quote, sources)
    found = (
        _INDEPENDENT.search(_compact(notice.preparation_quote))
        if separate else next((m for s in sources if (m := _INDEPENDENT.search(s))), None)
    )
    if prep.status == "UNKNOWN" and found and found["form"]:
        prep.evidence = (
            f"공고에서 요구한 {found['form']} 제출 준비가 되어 있는지 확인해야 합니다."
        )
    elif notice.preparation == "REQUIRED" and not separate:
        if prep.status == "CONFIRMED":
            prep.status = "UNKNOWN"
            prep.evidence = "별도 준비 절차가 실제로 필요한지 원문 확인이 필요합니다."
    elif (
        notice.preparation == "NONE" and not notice.preparation_quote and prep.status == "UNKNOWN"
        and prep.partner == "NOT_REQUIRED" and not found
    ):
        prep.status = "CONFIRMED"
        prep.evidence = "별도로 갖춰야 하는 필수 준비 사항이 없습니다."
    if prep.status == "CONFIRMED" and prep.partner == "UNKNOWN":
        prep.status = "UNKNOWN"
        prep.evidence = (
            "필수 협력기관의 확보 여부를 확인해야 합니다."
            if mandatory or quoted else "공동 참여가 필수인지 확인해야 합니다."
        )
    return result
