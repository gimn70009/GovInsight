"""Identify explicit eligibility requirements missing from the proposal checklist."""

import logging
import re
from dataclasses import dataclass

from app.domains.analysis.proposals.draft_models import ProposalDraftOutput
from app.domains.analysis.proposals.draft_sources import (
    _character_shingles,
    _jaccard,
    _normalize_evidence,
)
from app.domains.analysis.proposals.eligibility_scope import application_source_text
from app.domains.analysis.schemas.request import AnalysisDocumentRequest
from app.domains.analysis.schemas.result import (
    CompanyEvidenceLevel,
    EvidenceOrigin,
    PreparationChecklistItem,
    PreparationWorkType,
    RequirementLevel,
    RequirementSource,
    RequirementStage,
)

logger = logging.getLogger("app.domains.analysis.proposals.drafting")


@dataclass(frozen=True)
class _RequirementCandidate:
    kind: str
    excerpt: str
    origin: EvidenceOrigin
    attachment_name: str | None
    location: str


def _supplement_missing_eligibility_requirements(
    draft: ProposalDraftOutput,
    document: AnalysisDocumentRequest,
) -> None:
    items = draft.preparation.eligibility_checklist
    candidates = sorted(
        _extract_high_confidence_requirements(document),
        key=lambda candidate: {
            "CONSORTIUM": 0,
            "SIMULTANEOUS_APPLICATION": 1,
            "CERTIFICATION": 2,
            "OPERATING_PERIOD": 3,
        }[candidate.kind],
    )
    covered_count = 0
    supplemented_count = 0
    unresolved_count = 0
    for candidate in candidates:
        if _requirement_is_covered(candidate, items):
            covered_count += 1
            continue
        if len(items) >= 12:
            unresolved_count += 1
            continue
        items.append(_requirement_checklist_item(candidate))
        supplemented_count += 1
    logger.info(
        "지원 조건 원문 대조 완료. detection_id=%s candidate_count=%s "
        "covered_count=%s supplemented_count=%s unresolved_count=%s",
        document.detection_id,
        len(candidates),
        covered_count,
        supplemented_count,
        unresolved_count,
    )


def _extract_high_confidence_requirements(
    document: AnalysisDocumentRequest,
) -> list[_RequirementCandidate]:
    sources = [
        (EvidenceOrigin.NOTICE_BODY, None, "게시글 본문", document.content_text or ""),
        *(
            (
                EvidenceOrigin.ATTACHMENT,
                attachment.file_name,
                attachment.file_name,
                attachment.extracted_text or "",
            )
            for attachment in document.attachments
            if attachment.extracted_text and attachment.extracted_text.strip()
        ),
    ]
    raw_candidates: list[_RequirementCandidate] = []
    for origin, attachment_name, location, text in sources:
        for clause in _requirement_clauses(application_source_text(text)):
            kind = _requirement_kind(clause)
            if kind is None:
                continue
            raw_candidates.append(
                _RequirementCandidate(
                    kind=kind,
                    excerpt=clause,
                    origin=origin,
                    attachment_name=attachment_name,
                    location=location,
                )
            )
    candidates = _deduplicate_requirement_candidates(raw_candidates)
    logger.info(
        "지원 조건 후보 중복 제거 완료. detection_id=%s raw_candidate_count=%s "
        "deduplicated_candidate_count=%s",
        document.detection_id,
        len(raw_candidates),
        len(candidates),
    )
    return candidates


def _deduplicate_requirement_candidates(
    candidates: list[_RequirementCandidate],
) -> list[_RequirementCandidate]:
    deduplicated: list[_RequirementCandidate] = []
    for candidate in candidates:
        if any(_same_requirement(candidate, existing) for existing in deduplicated):
            continue
        deduplicated.append(candidate)
    return deduplicated


def _same_requirement(
    left: _RequirementCandidate,
    right: _RequirementCandidate,
) -> bool:
    if left.kind != right.kind:
        return False
    left_normalized = _normalize_evidence(left.excerpt)
    right_normalized = _normalize_evidence(right.excerpt)
    if left_normalized == right_normalized:
        return True
    if sorted(re.findall(r"\d+", left.excerpt)) != sorted(
        re.findall(r"\d+", right.excerpt)
    ):
        return False
    left_shingles = _character_shingles(left_normalized)
    right_shingles = _character_shingles(right_normalized)
    return _jaccard(left_shingles, right_shingles) >= 0.72


def _requirement_clauses(text: str) -> list[str]:
    clauses: list[str] = []
    for raw_clause in re.split(r"(?<=[.!?。])\s+|[\r\n]+", text):
        clause = re.sub(r"^[\s○●■□▪·\-*]+", "", raw_clause).strip()
        clause = re.sub(r"\s+", " ", clause)
        if 15 <= len(clause) <= 300:
            clauses.append(clause)
    return clauses


def _requirement_kind(clause: str) -> str | None:
    normalized = re.sub(r"\s+", "", clause)
    if any(
        term in normalized
        for term in ("선정후", "협약체결후", "평가결과확정", "사업종료후")
    ):
        return None
    has_number = bool(re.search(r"\d+", normalized))
    if (
        has_number
        and ("컨소시엄" in normalized or "기관" in normalized)
        and any(term in normalized for term in ("구성", "참여"))
        and any(term in normalized for term in ("최소", "이상", "형태", "개기관"))
    ):
        return "CONSORTIUM"
    if (
        "동시" in normalized
        and any(term in normalized for term in ("신청", "제출", "접수"))
        and any(term in normalized for term in ("양국", "국내", "해외", "상대국", "정부"))
    ):
        return "SIMULTANEOUS_APPLICATION"
    if (
        any(term in normalized for term in ("인정서", "인증서", "허가증"))
        and any(term in normalized for term in ("보유", "필수", "하여야", "해야"))
    ):
        return "CERTIFICATION"
    if (
        has_number
        and any(term in normalized for term in ("창업", "설립", "사업개시"))
        and "년" in normalized
        and any(term in normalized for term in ("이상", "경과", "이내", "미만"))
    ):
        # A company-age branch in a document table selects evidence to submit;
        # it does not establish a minimum/maximum age for participation.
        submission_rule = re.search(
            r"(?:서류|제표|보고서|증명|확인서).*(?:제출|대체)|제출.*(?:서류|제표|보고서|증명)",
            normalized,
        )
        eligibility_rule = re.search(
            r"신청자격|지원대상|(?:신청|참여)(?:할수|가능)|(?:기업|기관)만(?:신청|참여)",
            normalized,
        )
        if submission_rule and not eligibility_rule:
            return None
        return "OPERATING_PERIOD"
    return None


def _requirement_is_covered(
    candidate: _RequirementCandidate,
    items: list[PreparationChecklistItem],
) -> bool:
    candidate_evidence = _normalize_evidence(candidate.excerpt)
    candidate_numbers = set(re.findall(r"\d+", candidate.excerpt))
    for item in items:
        source_excerpt = item.source.excerpt if item.source is not None else ""
        source_evidence = _normalize_evidence(source_excerpt)
        if source_evidence and (
            candidate_evidence in source_evidence or source_evidence in candidate_evidence
        ):
            return True
        visible = " ".join((item.title, item.detail, source_excerpt))
        visible_tokens = _requirement_tokens(visible)
        candidate_tokens = _requirement_tokens(candidate.excerpt)
        overlap = len(candidate_tokens & visible_tokens) / max(1, len(candidate_tokens))
        if overlap >= 0.65 and candidate_numbers <= set(re.findall(r"\d+", visible)):
            return True
    return False


def _requirement_tokens(value: str) -> set[str]:
    return {
        token.casefold()
        for token in re.findall(r"[가-힣A-Za-z0-9]+", value)
        if len(token) >= 2 or token.isdigit()
    }


def _requirement_checklist_item(
    candidate: _RequirementCandidate,
) -> PreparationChecklistItem:
    title, action, work_type = {
        "CONSORTIUM": (
            "공고에서 요구하는 컨소시엄 구성 여부",
            "사업담당자가 요구된 기관 수와 유형을 기준으로 현재 컨소시엄 구성을 확인합니다.",
            PreparationWorkType.INTERNATIONAL_PARTNER,
        ),
        "SIMULTANEOUS_APPLICATION": (
            "복수 기관 또는 국가의 동시 신청 여부",
            "사업담당자가 각 신청기관의 제출 일정과 최종 접수 완료 여부를 함께 확인합니다.",
            PreparationWorkType.EXTERNAL_CONFIRMATION,
        ),
        "CERTIFICATION": (
            "공고에서 요구하는 인정서 또는 인증서 보유 여부",
            "담당 부서가 요구된 인정서 또는 인증서의 보유 여부와 유효기간을 확인합니다.",
            PreparationWorkType.INTERNAL_CONFIRMATION,
        ),
        "OPERATING_PERIOD": (
            "공고에서 요구하는 설립 또는 사업 운영 기간 충족 여부",
            "경영지원팀이 사업자등록 정보로 공고에서 요구하는 운영 기간 충족 여부를 확인합니다.",
            PreparationWorkType.INTERNAL_CONFIRMATION,
        ),
    }[candidate.kind]
    if candidate.kind == "CONSORTIUM" and not _is_international_requirement(
        candidate.excerpt
    ):
        work_type = PreparationWorkType.DOMESTIC_PARTNER
    return PreparationChecklistItem(
        title=title,
        detail=(
            f"공고 원문에 '{candidate.excerpt}' 조건이 있으나 현재 충족 여부는 "
            "확인되지 않았습니다."
        ),
        next_action=action,
        requirement_level=RequirementLevel.MANDATORY,
        stage=RequirementStage.APPLICATION,
        applies_to="신청기관 또는 컨소시엄",
        source=RequirementSource(
            origin=candidate.origin,
            attachment_name=candidate.attachment_name,
            section_title="신청자격 및 지원조건 자동 검수",
            location=candidate.location,
            excerpt=candidate.excerpt,
        ),
        company_evidence_level=CompanyEvidenceLevel.UNKNOWN,
        work_type=work_type,
    )


def _is_international_requirement(excerpt: str) -> bool:
    if any(term in excerpt for term in ("해외", "국외", "외국", "상대국", "양국")):
        return True
    labels = {
        label.casefold()
        for pattern in (
            r"(?:^|[\s+,(])([가-힣A-Za-z]{2,12})(?=\s*(?:기관|기업|대학|연구기관))",
            r"(?:^|[\s+,(])([가-힣A-Za-z]{2,12})\s*\d+\s*개\s*(?=기관|기업)",
        )
        for label in re.findall(pattern, excerpt)
        if label not in {"국내", "주관", "공동", "참여", "연구개발"}
    }
    return len(labels) >= 2
