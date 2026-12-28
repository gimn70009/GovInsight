"""Select source excerpts and match checklist evidence to the original text."""

import json
import logging
import re
from dataclasses import dataclass

from app.domains.analysis.schemas.request import AnalysisDocumentRequest
from app.domains.analysis.schemas.result import EvidenceOrigin, PreparationChecklistItem

logger = logging.getLogger("app.domains.analysis.proposals.drafting")

PROPOSAL_NOTICE_SHARE = 14_000

PROPOSAL_EVIDENCE_KEYWORDS = (
    "신청",
    "접수",
    "마감",
    "자격",
    "지원대상",
    "지원조건",
    "제출",
    "서류",
    "양식",
    "평가",
    "선정",
    "컨소시엄",
    "참여기관",
    "제외",
    "협약",
    "기업부설연구소",
    "LOI",
    "MOU",
)


def _character_shingles(value: str, size: int = 3) -> set[str]:
    if len(value) <= size:
        return {value} if value else set()
    return {value[index : index + size] for index in range(len(value) - size + 1)}


def _jaccard(left: set[str], right: set[str]) -> float:
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)


def _verified_items(
    items: list[PreparationChecklistItem],
    notice_text: str,
    attachment_texts: dict[str, str],
) -> list[PreparationChecklistItem]:
    verified: list[PreparationChecklistItem] = []
    for item in items:
        source = item.source
        if source is None:
            continue
        if source.origin == EvidenceOrigin.NOTICE_BODY:
            evidence_text = notice_text
        elif source.origin == EvidenceOrigin.ATTACHMENT and source.attachment_name:
            evidence_text = attachment_texts.get(source.attachment_name, "")
            if not evidence_text:
                for text in attachment_texts.values():
                    markers = list(re.finditer(r"(?m)^\[파일:\s*([^\]\r\n]+)\]\s*\n", text))
                    for index, marker in enumerate(markers):
                        if (
                            _normalize_evidence(marker[1])
                            != _normalize_evidence(source.attachment_name)
                        ):
                            continue
                        stop = markers[index + 1].start() if index + 1 < len(markers) else len(text)
                        evidence_text = text[marker.end():stop]
                        break
                    if evidence_text:
                        break
        else:
            continue
        normalized_quote = _normalize_evidence(source.excerpt)
        if normalized_quote and normalized_quote in _normalize_evidence(evidence_text):
            verified.append(item)
    return verified


def _normalize_evidence(value: str) -> str:
    return re.sub(r"[\W_]+", "", value, flags=re.UNICODE).casefold()


def _submission_form_files(
    document: AnalysisDocumentRequest,
) -> list[tuple[str, str]]:
    candidates: list[tuple[str, str]] = []
    seen: set[str] = set()
    for attachment in document.attachments:
        outer_name = attachment.file_name
        if not any(keyword in outer_name for keyword in ("제출서류", "양식")):
            continue
        for inner_name in re.findall(
            r"\[파일:\s*([^\]\r\n]+)\]",
            attachment.extracted_text or "",
        ):
            normalized = _normalize_evidence(inner_name)
            if normalized and normalized not in seen:
                candidates.append((inner_name.strip(), outer_name))
                seen.add(normalized)
    return candidates


def _build_proposal_source_context(
    document: AnalysisDocumentRequest,
    max_chars: int,
) -> str:
    notice_limit = min(PROPOSAL_NOTICE_SHARE, max_chars // 2)
    notice_excerpt = _relevant_excerpt(document.content_text or "", notice_limit)
    remaining = max(0, max_chars - len(notice_excerpt))
    retained_blocks = _context_block_signatures(notice_excerpt)
    raw_attachment_chars = 0
    retained_attachment_chars = 0
    attachments = sorted(
        (
            attachment
            for attachment in document.attachments
            if attachment.extracted_text and attachment.extracted_text.strip()
        ),
        key=lambda attachment: _attachment_priority(attachment.file_name),
    )
    attachment_payload: list[dict[str, str]] = []
    for index, attachment in enumerate(attachments):
        if remaining <= 0:
            break
        slots_left = len(attachments) - index
        attachment_limit = min(remaining, max(1_500, remaining // max(1, slots_left)))
        excerpt = _relevant_excerpt(attachment.extracted_text or "", attachment_limit)
        if not excerpt:
            continue
        raw_attachment_chars += len(excerpt)
        excerpt = _deduplicate_context_excerpt(excerpt, retained_blocks)
        if not excerpt:
            continue
        retained_attachment_chars += len(excerpt)
        attachment_payload.append({"fileName": attachment.file_name, "excerpt": excerpt})
        remaining -= len(excerpt)
    logger.info(
        "사업 제안 입력 중복 제거 완료. detection_id=%s raw_attachment_chars=%s "
        "retained_attachment_chars=%s removed_chars=%s",
        document.detection_id,
        raw_attachment_chars,
        retained_attachment_chars,
        raw_attachment_chars - retained_attachment_chars,
    )
    return json.dumps(
        {
            "noticeExcerpt": notice_excerpt,
            "submissionFormFiles": [
                inner_name for inner_name, _outer_name in _submission_form_files(document)
            ],
            "attachmentExcerpts": attachment_payload,
        },
        ensure_ascii=False,
    )


@dataclass(frozen=True)
class _ContextBlockSignature:
    normalized: str
    shingles: set[str]
    numbers: tuple[str, ...]


def _deduplicate_context_excerpt(
    excerpt: str,
    retained: list[_ContextBlockSignature],
) -> str:
    unique_blocks: list[str] = []
    for block in _context_blocks(excerpt):
        signature = _context_block_signature(block)
        if signature is None:
            unique_blocks.append(block)
            continue
        if any(_same_context_block(signature, existing) for existing in retained):
            continue
        retained.append(signature)
        unique_blocks.append(block)
    return "\n".join(unique_blocks)


def _context_block_signatures(text: str) -> list[_ContextBlockSignature]:
    return [
        signature
        for block in _context_blocks(text)
        if (signature := _context_block_signature(block)) is not None
    ]


def _context_blocks(text: str) -> list[str]:
    blocks = [
        re.sub(r"\s+", " ", block).strip()
        for block in re.split(r"(?:\r?\n){1,}|(?<=[.!?。])\s+", text)
    ]
    return [block for block in blocks if block]


def _context_block_signature(block: str) -> _ContextBlockSignature | None:
    normalized = _normalize_evidence(block)
    if len(normalized) < 12:
        return None
    return _ContextBlockSignature(
        normalized=normalized,
        shingles=_character_shingles(normalized, size=5),
        numbers=tuple(sorted(re.findall(r"\d+", block))),
    )


def _same_context_block(
    left: _ContextBlockSignature,
    right: _ContextBlockSignature,
) -> bool:
    if left.normalized == right.normalized:
        return True
    if left.numbers != right.numbers:
        return False
    length_ratio = min(len(left.normalized), len(right.normalized)) / max(
        len(left.normalized), len(right.normalized)
    )
    if length_ratio < 0.8:
        return False
    return _jaccard(left.shingles, right.shingles) >= 0.88


def _attachment_priority(file_name: str) -> tuple[int, str]:
    normalized = file_name.casefold()
    priority = 0 if any(word in normalized for word in ("양식", "서류", "붙임")) else 1
    return priority, normalized


# A long application form can otherwise consume the budget before the evaluation table.
_PLAN_SECTION_HEADINGS = (
    re.compile(r"(?:평가|심사|선정)\s*(?:항목|지표|기준|배점)|배점\s*표"),
    re.compile(r"(?:지원|모집|사업화|공모)\s*분야|과업\s*(?:범위|내용)|제안\s*요청\s*내용"),
)


def _relevant_excerpt(text: str, limit: int) -> str:
    normalized = text.strip()
    if len(normalized) <= limit:
        return normalized
    positions = sorted(
        {
            match.start()
            for keyword in PROPOSAL_EVIDENCE_KEYWORDS
            for match in re.finditer(re.escape(keyword), normalized, flags=re.IGNORECASE)
        }
    )
    ranges = [(0, min(600, len(normalized)))]
    if limit >= 2_400:
        # Reserve at most one quarter of the existing excerpt for these sections.
        width = min(800, limit // 8)
        for heading in _PLAN_SECTION_HEADINGS:
            match = heading.search(normalized)
            if match:
                start = max(0, match.start() - 48)
                ranges.append((start, min(len(normalized), start + width)))
    ranges.extend(
        (max(0, position - 280), min(len(normalized), position + 520))
        for position in positions
    )
    chunks: list[str] = []
    used_ranges: list[tuple[int, int]] = []
    used_chars = 0
    for start, end in ranges:
        if used_chars >= limit:
            break
        if any(start < used_end and end > used_start for used_start, used_end in used_ranges):
            continue
        chunk = normalized[start:end]
        chunk = chunk[: max(0, limit - used_chars)]
        if chunk:
            chunks.append(chunk)
            used_ranges.append((start, start + len(chunk)))
            used_chars += len(chunk)
    return "\n...\n".join(chunks)
