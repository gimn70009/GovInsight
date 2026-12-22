"""Separate the applicant's obligations from benefits delivered to other parties."""

import re
from dataclasses import dataclass, field

# All inputs here use the same compact normalization as preference search.
_MANAGER = r"(?:주관|운영|멘토|관리|수행|전담)기관"
_OPERATOR = re.compile(r"(" + _MANAGER + r")(?:을|를)?(?:모집|선정|공모)")
_OPERATOR_LINE = re.compile(
    r"(?:모집대상|모집역할|신청대상|모집분야)[:：](" + _MANAGER + r")(?:$|[.(])"
    r"|(" + _MANAGER + r")(?:을|를)모집합니다"
)
_RECIPIENT = re.compile(
    _MANAGER + r"(?:에게|에)(?!서|선정|신청|제출|문의|위탁|보고)"
    r"|" + _MANAGER + r"(?:대상|지원내용|지원혜택|혜택|에대한지원|의성과|의실증)"
)
_FOR_CLIENT = re.compile(
    r"(?:창업|참여|선정|수혜|지원대상|도입|입주|중소)기업(?:에|을|대상|의)|"
    r"스타트업(?:에|을|대상)|기업당|기업지원|지원금집행"
)
_DUTY = re.compile(
    _MANAGER + r"(?:의)?(?:주요)?(?:역할|업무|과업|수행|담당|책무)"
    r"|" + _MANAGER + r"(?:이|은|가).{0,48}(?:직접|수행|구축|개발|운영)"
    r"|과업(?:내용|범위)|수행업무|직접(?:개발|구축|수행)"
)
_AGENCY = re.compile(r"(?:수탁|전담|지원|전문|관리)기관.{0,50}컨설팅(?:지원|제공|수행|담당)")
_IMPLEMENTATION = re.compile(r"(?:시스템|설비)(?:설계)?(?:구축|설치)")
_SUPPLIER = re.compile(r"공급(?:기업|사|업체)|납품(?:기업|사|업체)")
_SPECIALIST = re.compile(
    r"(?:공급기업|공급업체|공급사)[)）:：은는\s]*(?:[가-힣a-z0-9]{1,28}\()?"
    r"([가-힣a-z0-9]{2,14}?)(?:자동화)?(?:시스템)?(?:si기업|si업체|솔루션보유기업)"
)
_REGISTRY = re.compile(r"공급(?:기업|업체)[’'”]?[\(‘'“]?(?:pool|풀|명부|목록)[’'”)]?(?:에)?등록")
_OPTIONAL = re.compile(r"우대|권장|가점|예시|선택사항|등록방법|등록안내|등록불필요|미등록가능")


@dataclass
class ApplicantScope:
    operator: str = ""
    supplier_requirement: str = ""
    specialty: str = ""
    registry: str = ""
    delivery: str = ""
    external_consulting: bool = False
    operator_benefits: set[str] = field(default_factory=set)
    operator_work: set[str] = field(default_factory=set)

    @classmethod
    def from_notice(cls, title: str, kind: str, opening: list[str]) -> "ApplicantScope":
        match = _OPERATOR.search(title)
        if not match:
            match = next((m for line in opening if (m := _OPERATOR_LINE.search(line))), None)
        if not match:
            return cls()
        operator = match[1] or match[2]
        if operator in {"주관기관", "수행기관"} and kind in {"연구개발", "용역·입찰", "실증"}:
            return cls()
        # A mixed call needs the selected applicant role, not a document-wide override.
        if re.search(r"(?:참여기업|수혜기업|공급기업|도입기업|창업기업)(?:및|과|모집|선정)", title):
            return cls()
        return cls(operator=operator)

    def observe(self, heading: str, text: str, quote: str) -> None:
        if self.operator:
            if not _FOR_CLIENT.search(text) and (
                _RECIPIENT.search(text) or _RECIPIENT.search(heading)
            ):
                self.operator_benefits.add(text)
            if _DUTY.search(text) or (_DUTY.search(heading) and not _FOR_CLIENT.search(text)):
                self.operator_work.add(text)
        if _AGENCY.search(text) and not _SUPPLIER.search(text):
            self.external_consulting = True
        if _OPTIONAL.search(text) or not _SUPPLIER.search(text):
            return
        if _IMPLEMENTATION.search(text):
            self.delivery = quote
        if _REGISTRY.search(text):
            self.registry = quote
        if match := _SPECIALIST.search(text):
            self.specialty = match[1]
            self.supplier_requirement = quote

    def benefits_operator(self, quote: str) -> bool:
        return bool(quote) and any(quote in line for line in self.operator_benefits)

    def operator_performs(self, quote: str) -> bool:
        return bool(quote) and any(quote in line for line in self.operator_work)
