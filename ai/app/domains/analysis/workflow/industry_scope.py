"""Explicit industry coverage for the selectable sectors. Size alone is not a sector."""

import re
from dataclasses import dataclass, field

_ELECTRONICS = {
    "반도체",
    "디스플레이",
    "전자부품",
    "이차전지",
    "전기·전자장비",
    "센서",
    "광학·정밀기기",
}
_MACHINERY = {"산업기계", "로봇", "중공업"}
_TRANSPORT = {"자동차·부품", "항공·우주", "조선", "철도"}
_SECTORS = {
    "전자산업": (_ELECTRONICS, r"전자산업|전자제품제조업|전자제조업"),
    "기계산업": (_MACHINERY, r"기계산업|기계제조업"),
    "운송장비 제조업": (_TRANSPORT, r"운송장비제조업"),
    "제조업": (
        _ELECTRONICS | _MACHINERY | _TRANSPORT | {"철강"},
        r"중소제조기업|제조중소기업|제조업(?:체)?|제조기업",
    ),
}
_TARGET = re.compile(
    r"(?:대상|신청자격|참여자격|지원분야|모집분야|대상업종|지원업종|모집업종|도입기업|수혜기업)"
)
_LIMIT = re.compile(
    r"한정|국한|전용|(?:기업|업체|업)만|제조업중(?!소기업)|지정업종|특정업종|세부업종"
)
_BOUNDARY = r"(?:^|[()【】\[\]:：,·◦○]|대상|자격|업종|분야|국내|전국|관내|소재|도입기업|중소)"
_GROUPS = {
    name: re.compile(_BOUNDARY + rf"(?:{pattern})(?!계|동향|관련서비스|지원기관)")
    for name, (_, pattern) in _SECTORS.items()
}
_EXCLUDE = re.compile(r"제외(?!하지않)|지원불가|신청불가|대상이아[닌니]")
_NONTARGET = re.compile(r"예시|전년도|과거사례|평가항목|추진배경|실적증명|문의처|산업동향")
_SIZE_ONLY = re.compile(
    r"(?:신청|지원|모집|참여|대상|업종|자격|국내|소재|중소|중견|대기업|창업|벤처|기업|법인|"
    r"사업자|소상공인|규모|제한없음|무관|모든|전체|모두|가능|전국|및|또는|입니다|[은는이가]|[\W_])+"
)


def has_sector_evidence(quote: str) -> bool:
    """A general company size or an unrestricted list is not an adjacent industry."""
    text = "".join(quote.split())
    if _SIZE_ONLY.fullmatch(text) or "업종무관" in text:
        return False
    # Require a sector in the excerpt. '창업기업 지원역량' also matches '기업 지원'.
    return bool(re.search(
        r"제조|생산업|가공업|소재부품|소부장|장비|기계|전자|전기|배터리|전지|금속|광학|"
        r"정밀기기|반도체|디스플레이|센서|자동차|모빌리티|운송|물류|항공|우주|철강|"
        r"중공업|조선(?!시대|왕조|일보)|선박|철도|로봇|에너지|화학|바이오|소프트웨어",
        text,
    ))


@dataclass
class IndustryScope:
    groups: dict[str, str] = field(default_factory=dict)
    excluded: set[str] = field(default_factory=set)

    def read_exclusions(self, source: str, choices: list[str]) -> None:
        for line in source.splitlines():
            if not any(word in line for word in ("제외", "불가", "대상이")):
                continue
            text = "".join(line.split())
            if _NONTARGET.search(text) or "제외하지않" in text:
                continue
            # Keep a positive parent scope when just one named exception follows it.
            prefix = re.split(r"[(,※](?=[^()]{1,30}제외)", text, maxsplit=1)[0]
            if prefix != text and not _EXCLUDE.search(prefix) and len(line) <= 180:
                self.observe("", prefix, " ".join(line.split()))
            for name in choices:
                sector = re.escape(name.replace(" ", ""))
                if re.search(
                    rf"(?:지원|신청)?제외(?:산업|분야|업종|대상)[:：]?(?:[가-힣]+[,·])*{sector}"
                    rf"|{sector}(?:분야|업종|산업|기업|제조업)?(?:은|는)?(?:지원)?(?:{_EXCLUDE.pattern})",
                    text,
                ):
                    self.excluded.add(name)

    def observe(self, heading: str, text: str, quote: str) -> None:
        if _LIMIT.search(text) or _NONTARGET.search(text):
            return
        if not (
            _TARGET.search(text)
            or _TARGET.search(heading)
            or re.search(
                r"(?:제조기업|제조업체|제조업|전자산업|기계산업)(?:전반|전체|을대상|지원|모집|에한해)",
                text,
            )
        ):
            return
        for name, pattern in _GROUPS.items():
            if pattern.search(text):
                if len(quote) > len(self.groups.get(name, "")):
                    self.groups[name] = quote

    def coverage(self, choices: list[str]) -> tuple[str, list[str], str] | None:
        for group, quote in self.groups.items():
            members = _SECTORS[group][0]
            matches = [c for c in choices if c in members and c not in self.excluded]
            if matches:
                return group, matches, quote
        return None
