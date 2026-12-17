"""Keep list rows together and verify only omissions reported against the parser's catalog."""

import re
from collections.abc import Callable

from app.domains.report.evidence import select_report_evidence
from app.domains.submission.schemas import (
    ConditionAddition,
    Document,
    MissingDocument,
    NotesDraft,
    NotesRequest,
    SubmissionReview,
)

_SECTION = re.compile(r"(?:제출|신청|구비|접수)[ \t]*(?:서류|자료|목록)")
_END = re.compile(
    r"(?m)^[ \t□■○◦●ㅇ•·\-]*(?:\d+[.)]\s*)?(?:문의처|평가\s*기준|선정\s*절차|"
    r"지원\s*자격|작성\s*예시|참고\s*자료|첨부\s*목록|[가-힣]{2}\s*방법\s*[:：])"
)
_GAP = "\n[일부 원문 생략: 누락 부분은 확인되지 않음]\n"
_COPY = re.compile(r"(원본|사본)\s*(?:각\s*)?(\d+)\s*(부|매)")
_CONTINUATION = re.compile(r"\s*(?:(?:및|또는)[ \t]+|(?:각[ \t]*)?\d+[ \t]*(?:부|매))")
_POSSIBILITY = re.compile(r"가능|할\s*수\s*있")
_NUMBERED = re.compile(r"^[（(]?(\d{1,3})([.)）])\s*(\D.*)$")


def select_context(source: str, budget: int) -> str:
    if len(source) <= budget:
        return source
    # General-purpose excerpts may keep just the heading when blank lines separate rows.
    blocks = []
    remaining = budget * 2 // 3
    end = 0
    for heading in _SECTION.finditer(source):
        if heading.start() < end or remaining < 100:
            continue
        start = source.rfind("\n", 0, heading.start()) + 1
        if heading.start() - start > 120:
            continue
        stop = _END.search(source, heading.end(), heading.end() + 8000)
        end = min(stop.start() if stop else len(source), start + 8000, start + remaining)
        if end < len(source):
            end = source.rfind("\n", start, end + 1)
        if end <= heading.end():
            continue
        blocks.append(source[start:end])
        remaining -= end - start + len(_GAP)
    if not blocks:
        return select_report_evidence(source, budget).text
    prefix = _GAP.join(blocks)
    rest = select_report_evidence(source, budget - len(prefix) - len(_GAP)).text
    return prefix + (_GAP + rest if rest else "")


def _in_section(row: MissingDocument, text: str) -> bool:
    if not _SECTION.search(row.heading) or row.heading not in text or not row.quote.strip():
        return False
    # A proper substring such as "신청서" is not evidence for the full list row.
    for match in re.finditer(re.escape(row.quote), text):
        left, right = match.span()
        heading = text.rfind(row.heading, max(0, left - 12000), left)
        if heading < 0 or _END.search(text, heading + len(row.heading), left):
            continue
        start = text.rfind("\n", 0, left) + 1
        end = text.find("\n", right)
        if end >= 0 and _CONTINUATION.match(text, end):
            continue
        if not text[start:left].strip() and not text[right : end if end >= 0 else None].strip():
            return True
    return False


def _same_row(excerpt: str, quote: str) -> bool:
    first = quote.strip().splitlines()[0].strip()
    return any(line.strip() == first for line in excerpt.splitlines()) or excerpt.strip() == quote


def _already_listed(doc: Document, quote: str) -> bool:
    first = quote.strip().splitlines()[0].strip()
    if re.match(r"^(?:[①-⑳]|\d+[.)]|[가-하][.)])", first):
        # An excerpt may cover multiple numbered rows. Only the named one is in the catalog.
        if "".join(doc.title.split()) not in "".join(first.split()):
            return False
    return _same_row(doc.excerpt, quote)


def _stage(heading: str) -> str | None:
    for indicator, stage in (
        ("협약", "AGREEMENT"),
        ("선정 후", "POST_SELECTION"),
        ("평가", "EVALUATION"),
        ("신청", "APPLICATION"),
        ("접수", "APPLICATION"),
    ):
        if indicator in heading:
            return stage
    return None


def _uncovered_number(request: NotesRequest, review: SubmissionReview) -> bool:
    # Check continuity across the union. The model returns omissions, not the whole sequence.
    for source in request.sources:
        known = [d.excerpt for d in request.documents if d.sourceId == source.id]
        known.extend(d.quote for d in review.missingDocuments if d.sourceId == source.id)
        covered = {line.strip() for quote in known for line in quote.splitlines()}
        active = False
        previous = None
        for raw in source.text.splitlines():
            line = raw.strip()
            if _SECTION.search(line) and len(line) <= 60 and not _NUMBERED.match(line):
                active, previous = True, None
            elif _END.match(line) or line.startswith("[일부 원문 생략"):
                active = False
            if not active or not (marker := _NUMBERED.match(line)):
                continue
            number, style = int(marker[1]), marker[2]
            if previous == (number - 1, style) and line not in covered:
                return True
            previous = (number, style) if line in covered else None
    return False


def verified_review(
    draft: NotesDraft,
    original: NotesRequest,
    selected: NotesRequest,
    valid_sentence: Callable[[str, str, str], bool],
) -> tuple[SubmissionReview, bool]:
    sources = {s.id: s.text for s in original.sources}
    shown = {s.id: s.text for s in selected.sources}
    catalog = {doc.id: doc for doc in selected.documents}
    review = SubmissionReview()
    rejected = False
    seen = set()

    def checked(item: MissingDocument | ConditionAddition):
        nonlocal rejected
        conditions = [
            c
            for c in item.conditions
            if c.quote.strip()
            and c.quote in item.quote
            and valid_sentence(c.quote, c.text, c.quote)
            and bool(_POSSIBILITY.search(c.quote)) == bool(_POSSIBILITY.search(c.text))
            and _COPY.findall(c.quote) == _COPY.findall(c.text)
        ]
        rejected |= len(conditions) != len(item.conditions)
        return conditions

    for row in draft.missingDocuments:
        if not _in_section(row, sources.get(row.sourceId, "")) or not _in_section(
            row, shown.get(row.sourceId, "")
        ):
            rejected = True
            continue
        key = row.sourceId, row.heading, row.quote.strip().splitlines()[0].strip()
        stage = _stage(row.heading)
        if key in seen or any(
            d.sourceId == row.sourceId
            and _already_listed(d, row.quote)
            and (not stage or not d.stage or stage == d.stage)
            for d in original.documents
        ):
            rejected = True
            continue
        seen.add(key)
        review.missingDocuments.append(row.model_copy(update={"conditions": checked(row)}))

    reviewed = set()
    for addition in draft.conditionAdditions:
        doc = catalog.get(addition.documentId)
        if (
            not doc
            or doc.id in reviewed
            or not addition.quote.strip()
            or addition.quote not in sources[doc.sourceId]
            or addition.quote not in shown[doc.sourceId]
            or doc.title not in addition.quote
            or not (
                _same_row(doc.excerpt, addition.quote)
                or doc.excerpt in addition.quote
                or addition.quote in doc.excerpt
            )
        ):
            rejected = True
            continue
        reviewed.add(doc.id)
        conditions = checked(addition)
        if conditions:
            review.conditionAdditions.append(addition.model_copy(update={"conditions": conditions}))
    return review, rejected or _uncovered_number(selected, review)
