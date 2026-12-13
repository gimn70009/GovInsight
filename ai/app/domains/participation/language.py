"""Korean prose policy and a source-bound check, without transliteration or model calls."""

import re
from collections.abc import Iterable

KOREAN_PROSE_POLICY = (
    "설명은 자연스러운 한국어·한글로 쓰고 한자 혼용 금지. "
    "근거의 공식명칭·고유명사·약어와 원문 인용은 보존.\n"
)

_HANJA = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U0003ffff]+")


def has_ungrounded_hanja(text: str, quotes: Iterable[str]) -> bool:
    """Require each Han-character run to occur in an associated source quotation."""
    evidence = tuple(quotes)
    return any(not any(run in quote for quote in evidence) for run in _HANJA.findall(text))
