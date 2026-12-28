"""Identify who receives workforce support and whether it funds the operator's work."""

import re
from dataclasses import dataclass

HIRING = "인력·채용"
TRAINING = "교육·훈련"
OPERATING_COST = "운영 인건비"
EMPLOYER_BENEFIT = "기업 직접 지원"

_OPEN = re.compile(
    r"(?:업종|산업)(?:에|과|의)?(?:제한(?:이)?없|무관|관계없이|상관없이|불문)|"
    r"(?:모든|전|전체)(?:업종|산업)|(?:모든|전체)(?:중소|중견)?기업"
    r"|업종(?:에)?구애받지않"
)
_EMPLOYER = re.compile(
    r"(?:지원|신청|참여|모집)대상[:：]?(?:국내|전국|관내)?(?:중소|중견|중소중견|벤처|창업)?기업"
    r"|(?:신규)?채용(?:한|하는)?기업|사업주(?:에게|를대상|에지원)"
)
_RESTRICTED = re.compile(
    r"(?:업종|산업)(?:에)?(?:한정|제한(?!이?없)|전용)|(?:기업|업체|업)만신청|"
    r"(?:대상|지원|신청)(?:업종|산업)[:：](?!무관|제한이?없|전업종|모든업종|전산업|모든산업)"
)
_NEGATIVE = re.compile(
    r"(?:지원|지급|계상|편성)(?:을|은|이)?(?:하지않|안됨|없|금지|불인정|안함|대상이?아[닌니])|"
    r"미지원|불인정|불가|제외|자부담|자체부담|"
    r"지급받지않|지급하지않|계상할수없|미지급|지원대상이?아[닌니]|증빙서류|중복지원|"
    r"별도(?:신청|선정)|전년도|지원예시|지원사업목록|작성요령|신청서류|지원여부|지원받은|"
    r"지원이력|지원받고있|지원대상에서|지원대상자격|(?:기관|기업)이부담"
)
_PAYMENT = (
    r"(?:의)?(?:을|를|에대한)?(?:최대|월|연|일부|전액|[0-9.,%만원천백]){0,16}"
    r"(?:지원(?!사업수행)|지급|보조|환급)"
)
_HIRE = re.compile(
    rf"(?:인건비|채용비용|채용비|고용비용|임금){_PAYMENT}"
    r"|(?:신규)?(?:채용|고용)(?:촉진|유지|창출)?(?:장려금|지원금)"
    r"|(?:인력|인재)(?:채용지원|매칭|알선)|(?:신규|청년)채용지원(?!자)"
    r"|(?:지원내용|지원혜택)[:：]?채용지원(?!자)"
)
_COURSE = re.compile(rf"(?:교육비|훈련비|수강료){_PAYMENT}")
_STAFF = re.compile(r"재직자|임직원|근로자|재직근로자|직원|직무교육|직업훈련")
_PROGRAM = re.compile(r"채용|고용|일자리|인력지원|인건비|인재매칭|교육비|훈련비|재직자")
_EMPLOYMENT = re.compile(r"채용|고용|인력매칭|인재매칭|재직자|임직원|근로자")
_OTHER = re.compile(
    r"(?:구직자|개인|교육생|훈련생|근로자)(?:에게|에지급|대상|모집)|"
    r"(?:교육|훈련|위탁|운영|수행)기관(?:을)?(?:모집|선정)|용역|입찰|수요조사|연구개발|기술개발|r&d"
)
_DEDICATED = re.compile(r"(?:전담|운영|투입)인력(?:의)?인건비")
_BUDGET = re.compile(r"운영비|정부지원사업비|지원예산|정부지원금")
_FUNDED = re.compile(r"인건비(?:를|의)?(?:지원(?!사업)|지급|보조|계상가능|편성가능|집행가능)")
_ACCOUNTING = re.compile(
    r"계상률|지급액|교직원|인건비(?:산출|정산|명세|입력|산정)|성과급|급여대장|참여율"
)


def third_party_training(quote: str) -> bool:
    """Funding for delivering instruction to students is not employee training."""
    return bool(
        re.search(r"실습기관|참여학생|실습생|교육생|현장멘토링|학생지도", quote)
        and not re.search(r"재직자|임직원|근로자|직원", quote)
        and re.search(r"운영|지도|멘토링|실습지원비|학생.{0,8}지원", quote)
    )


@dataclass
class WorkforceSupport:
    open_scope: bool = False
    employer: bool = False
    restricted: bool = False
    hiring: str = ""
    training: str = ""
    operating: str = ""
    specialist: str = ""

    def observe(self, title: str, heading: str, text: str, quote: str, operator: str) -> None:
        """Use compact text for matching and keep the original row for the score."""
        if _NEGATIVE.search(text) or _NEGATIVE.search(heading):
            return
        if operator:
            if not _DEDICATED.search(text) or re.search(
                r"(?:창업|참여|입주|수혜|선정|도입|지원대상)기업|스타트업", heading + text
            ):
                return
            # A budget row may name the expense without repeating the agency in each cell.
            if _BUDGET.search(heading + text) or (
                (operator in heading + text or "사업비" in heading + text) and _FUNDED.search(text)
            ):
                self.operating = self.operating or quote
            return
        self.open_scope |= bool(_OPEN.search(text))
        self.employer |= bool(_EMPLOYER.search(text))
        self.restricted |= bool(_RESTRICTED.search(text))
        if _OTHER.search(title) or _OTHER.search(text):
            return
        if (
            _HIRE.search(text) and not _ACCOUNTING.search(text)
            and not re.search(r"전담인력|참여인력|운영비|채용지원자", text)
        ):
            self.hiring = self.hiring or quote
            if re.search(r"(?:전문|연구)(?:인력|인재)(?:을|를)?(?:신규)?(?:채용|매칭)", text):
                self.specialist = self.specialist or quote
        if _COURSE.search(text) and (_STAFF.search(title) or _STAFF.search(heading + text)):
            self.training = self.training or quote

    def primary(self, title: str, proof: str, covered: bool) -> bool:
        if self.restricted and not covered:
            return False
        if not (_PROGRAM.search(title) or _EMPLOYMENT.search(proof)):
            return False
        return self.open_scope or self.employer or covered
