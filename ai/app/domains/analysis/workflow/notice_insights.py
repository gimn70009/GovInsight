"""Sentence-level editing for the two notice insights, never for source excerpts."""

import re
from collections.abc import Callable

from app.domains.analysis.schemas.result import ProposalSection


def sentences(body: str) -> list[str]:
    # Keep decimal amounts, numeric dates and numbered clauses intact.
    return re.split(r"(?<=다\.)\s+", body.strip())


def without_sentences(body: str, omit: Callable[[str], bool]) -> str:
    lines = []
    changed = False
    for line in body.splitlines():
        if not line.strip():
            lines.append("")
            continue
        parts = sentences(line)
        kept = [part for part in parts if not omit(part)]
        changed |= len(kept) != len(parts)
        if kept:
            lines.append(line if len(kept) == len(parts) else " ".join(kept))
    if not changed:
        return body
    edited = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    return edited if len(edited) >= 10 else body


_DOUBLE_NEGATIVE = re.compile(
    r"(?:접수가\s*종료되지\s*않았으므로|종료된\s*접수가\s*아니므로|마감되지\s*않았으므로)?\s*"
    r"(?:현재\s*)?(?:신규\s*)?(?:신청|접수)(?:이|가|은|는)?\s*"
    r"불가능한\s*(?:상태|것)(?:는|은)?\s*아닙니다\."
)
_OPEN = re.compile(r"(?:신청|접수)(?:이|가|을|를)?\s*(?:할\s*수\s*있|가능합|받고\s*있|중입)")


def remove_repetitions(sections: list[ProposalSection]) -> None:
    seen: set[str] = set()

    def repeated(sentence: str) -> bool:
        key = " ".join(sentence.split())
        # Short, context-dependent conclusions can refer to different applicants.
        if len(key) < 15 or not key.endswith("다.") or key.startswith((
            "이 경우", "해당 요건", "다만 ", "단, ", "접수가 종료된 공고로",
        )):
            return False
        if key in seen:
            return True
        seen.add(key)
        return False

    for section in sections:
        if _DOUBLE_NEGATIVE.search(section.body):
            # Keep conditions, dates and references to other stages intact.
            if _OPEN.search(section.body):
                section.body = without_sentences(section.body, _DOUBLE_NEGATIVE.fullmatch)
            section.body = re.sub(
                r"(^|(?<=다\.)\s+)" + _DOUBLE_NEGATIVE.pattern,
                r"\1현재 신청할 수 있습니다.", section.body,
            )
        section.body = without_sentences(section.body, repeated)


def insert_detail(body: str, detail: str, anchor: str | None) -> str:
    """Keep the lead and paragraph structure. Never cut a sentence to fit the field."""
    if not detail or detail in body or not body.endswith(("다.", "다。")):
        return body
    if anchor:
        end = body.rindex(anchor) + len(anchor)
        edited = body[:end] + " " + detail + body[end:]
    else:
        edited = body + "\n\n" + detail
    return edited if len(edited) <= 1000 else body
