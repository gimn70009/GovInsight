"""Recover a submission list's explicit preference scope without inferring eligibility."""

import re

PREFERENCE_CONDITION = "해당 우대·가점을 신청하는 경우"


def preference_submission(quote: str, text: str) -> bool:
    if not quote or not text:
        return False
    # Normalized positions preserve the original section boundaries. Repeated
    # quotations must have the same scope; an ambiguous match is not promoted.
    positions = [i for i, char in enumerate(text) if not char.isspace()]
    compact = "".join(text[i] for i in positions)
    needle = re.sub(r"\s+", "", quote)
    matches = list(re.finditer(re.escape(needle), compact)) if needle else []
    if not matches:
        return False
    for match in matches:
        before = text[:positions[match.start()]]
        headings = list(re.finditer(r"(?m)^\s*(?:[□■]|\d+[.]\s+)\s*[^\n]+", before))
        block = before[headings[-1].start():] if headings else before[-1200:]
        if re.search(r"(?:과제|신청|지원)\s*유형[^\n]*우대", block):
            return False
        if not re.search(r"(?:우대|가점).{0,60}(?:증빙|서류|신청|받고자)", block):
            return False
        # A later common/required submission subsection starts a new obligation.
        last_preference = max(block.rfind("우대"), block.rfind("가점"))
        if re.search(r"(?:공통|모든|전체).{0,15}(?:제출|서류)", block[last_preference:]):
            return False
    return True
