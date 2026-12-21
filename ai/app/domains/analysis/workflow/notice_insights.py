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
