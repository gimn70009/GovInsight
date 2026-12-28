"""Look up every saved preference in the current document before the analysis call."""

import json
import re
import unicodedata
from dataclasses import dataclass, field

from app.domains.analysis.schemas.request import AnalysisDocumentRequest
from app.domains.analysis.workflow.applicant_scope import ApplicantScope
from app.domains.analysis.workflow.business_type import notice_kind
from app.domains.analysis.workflow.industry_scope import IndustryScope
from app.domains.analysis.workflow.notice_scope import current_sources, operating_budget_rows
from app.domains.analysis.workflow.workforce_support import (
    EMPLOYER_BENEFIT,
    HIRING,
    OPERATING_COST,
    TRAINING,
    WorkforceSupport,
    third_party_training,
)

# Search aliases are deliberately narrower than the settings picker. In particular,
# "AI" is not evidence of an agent, and prediction is not predictive maintenance.
_ALIASES = {
    "반도체": ("semiconductor",),
    "이차전지": ("2차전지",),
    "AI 에이전트": ("인공지능 에이전트", "AI agent"),
    "생성형 AI": ("생성형 인공지능", "generative AI"),
    "머신러닝": ("기계학습", "machine learning"),
    "대규모 언어모델": ("대형 언어모델", "LLM"),
    "자연어 처리": ("자연언어처리", "NLP"),
    "컴퓨터 비전": ("computer vision",),
    "데이터 분석": ("정보분석", "데이터 애널리틱스"),
    "추천·의사결정": ("추천 및 의사결정", "추천과 의사결정"),
    "예지보전": ("예측정비", "predictive maintenance"),
    "디지털 트윈": ("digital twin",),
    "기술 연구개발": ("기술 R&D",),
    "시제품 제작": ("시제품 개발", "프로토타입 제작"),
    "연구개발": ("R&D",),
    "실증·검증": ("현장 실증", "성능 검증"),
    "사업화·제품화": (
        "제품 사업화",
        "기술 사업화",
        "사업화 프로그램",
        "사업화 자금",
        "제품화 지원",
    ),
    "판로·수출": ("수출바우처", "수출지원", "판로개척", "해외전시회", "해외 판로", "수출 마케팅"),
    "설비·시스템 도입": ("설비 구축", "설비 도입", "시스템 도입", "설비 고도화"),
    "인증·시험": ("해외인증", "인증 비용", "시험 비용", "인증 취득"),
    "조사·컨설팅": ("전문 컨설팅", "경영 컨설팅", "시장 조사"),
    "자금·금융": ("정책 자금", "융자 지원", "금융 지원"),
    "교육·훈련": ("직무 교육", "직업 훈련", "전문 교육"),
    "시설·입주": ("입주 공간", "입주 지원", "입주기업 모집"),
    "공모전·경진대회": ("공모전", "경진대회"),
    "연구개발비 확보": ("연구개발비 지원", "연구개발비를 지원"),
    "실증 레퍼런스": ("현장 실증", "실증 지원", "실증 기회", "실증 결과물"),
    "특허·인증 확보": ("인증 취득 지원", "특허 출원 지원"),
    "신제품 사업화": ("신제품 사업화 지원", "제품 사업화 지원"),
    "해외 시장 진출": ("수출바우처", "해외 판로 개척"),
    "신규 고객 확보": (
        "바이어 매칭",
        "구매 상담회",
        "수요처 발굴",
        "해외 마케팅",
        "수출 마케팅",
        "수출, 마케팅",
    ),
    "후속 계약 확대": ("후속 계약", "후속 수주"),
    "협력 네트워크": ("협력사 매칭", "기업 간 교류"),
}
# Opportunities to meet buyers or discuss contracts are indirect outcomes.
_INDIRECT = {"신규 고객 확보", "후속 계약 확대", "직접 매출 확보", "신규 시장 진출"}
_AWARD = re.compile(
    r"지원(?:내용|혜택|유형|방식|범위|항목)|제공혜택|사업유형|기대성과|"
    r"비용보조|바우처[‘’'”」]?(?:를)?(?:발급|지급|제공)|"
    r"(?:구축|도입|개발|설치|개선|화|취득|인증|실증|개척|마케팅|수출|바우처)지원"
)
_OUTREACH = re.compile(r"바이어매칭|구매상담회|수요처발굴")
_INCIDENTAL = re.compile(
    r"지원센터|총괄표|집행기준|개인정보|(?:중점)?평가(?:지표|항목|기준|가점)|보유역량|"
    r"지원하지않|지원대상아님|지원안함|지원종료|실적증명|기존참여|"
    r"지원수요|동시신청|신청불가|문의처|개최일정|제출서류|제작이전|작성요령|분야별특화지원사업"
)
_LINK_ONLY = re.compile(r"지원사업배정및우대|지원사업(?:별|마다).{0,18}별도(?:신청|선정|심사)")
_SUPPORT_TABLE = re.compile(
    r"(?:사업|지원|과업|수행|과제|활용)\s*(?:내용|분야|항목|범위|유형)?\s*[(（]?\s*예시"
)
_DELIVERABLE = re.compile(
    r"(?:설치|구축|개발|도입|설계|제작|고도화).{0,40}(?:지원(?!사업|센터)|필수)"
)
_DOTS = re.compile(r"[\s·‧ㆍ・∙⋅/]+")
_SKIP = re.compile(
    r"제외|불인정|미지원|지원\s*(?:불가|금지|제한)|신청\s*불가|참여\s*불가|"
    r"대상이?\s*아[닌니]|예시|예를\s*들|전년도|기존\s*실적|지난해|"
    r"선정\s*(?:결과|사례)|동향|추진\s*배경|작성\s*(?:예|방법)"
)
_TARGET = re.compile(
    r"(?:모집|신청|지원|조사|대상|적용|공모|해당|참여)\s*(?:대상\s*)?"
    r"(?:산업|분야|업종|품목|기술|주제)|분야\s*요건|지원\s*대상|"
    r"(?:중점|전략|주력|특화|핵심)\s*(?:산업|분야|품목|기술)"
)
_WORK = re.compile(
    r"과업\s*(?:범위|내용|목표|명세|지시|[:：])|수행\s*(?:내용|업무|범위)|산출물|납품\s*대상"
    r"|요구\s*(?:기능|사항|기술)|개발\s*(?:내용|목표|범위)|연구\s*(?:내용|목표)|제안\s*요청\s*내용"
)
_TOPICS = {
    "기업 육성": re.compile(r"보유\s*기술|기업\s*요건|사업화\s*(?:분야|대상)|신청\s*자격"),
    "실증": re.compile(r"실증\s*(?:내용|과제|대상|기술|분야|목표)|테스트베드\s*대상"),
    "수요조사": re.compile(r"수요\s*조사\s*(?:분야|대상|내용)|제안\s*(?:분야|기술|대상)"),
    "교육·행사": re.compile(r"교육\s*(?:과정|주제|내용)|강의\s*(?:명|주제)|세미나\s*주제|커리큘럼"),
    "연구개발": re.compile(r"연구\s*주제|기술\s*개발\s*과제|연구개발\s*(?:내용|과제|목표)"),
}
# Role names denote the applying party. "참여기업" by itself is never a supplier.
_ROLE_TERMS = {
    "기술·서비스 공급기업": r"(?:공급|납품|서비스제공|기술제공)(?:기업|업체|사|기관)|납품사업자",
    "기술 도입·수요기업": r"(?:도입|수요)(?:기업|업체|기관)",
    "주관 연구기관": r"주관(?:연구개발|연구|개발)기관",
    "공동 연구기관": r"공동(?:연구개발|연구|개발)기관",
    "위탁 수행기관": r"위탁(?:연구개발|연구|수행)?기관|위탁사업자",
    "컨소시엄 참여기업": r"컨소시엄(?:참여기업|구성원|참여기관)|공동수급체",
    "지원사업 수혜기업": r"수혜기업|지원대상기업|지원기업모집|지원받는기업",
    "사업화 추진기업": r"사업화(?:추진|수행|주관|희망|참여)(?:기업|기관)|사업화를추진하는기업",
    "기술 수요조사 제안기업": r"(?:기술)?수요조사(?:서제출|제안|참여|서접수)|기술제안기업",
}
_ROLES = {key: re.compile(value) for key, value in _ROLE_TERMS.items()}
_APPLICANT = re.compile(r"모집|대상|신청|지원자격|참여자격|참여가능|제안자|공모|역할|접수|제출")
_ROLE_HEADING = re.compile(r"(?:모집|신청|지원|참여)(?:대상|자격|주체|역할)[:：)>】]?$")
_OTHER_PARTY = re.compile(
    r"연계기관|평가(?:주관)?기관|기존공급|파트너확보|전담기관|문의처|담당기관"
    r"|(?:공급기업|수요기관|수요기업|수요처)(?:과|와|을통해|으로부터|에지급|의구매)"
)
_SECONDARY = re.compile(
    r"(?:공통|분야별|분야|연계|후속|타)\s*지원사업\s*(?:목록|안내|현황|[>〉】]|$)"
    r"|별도\s*(?:안내|공고)|선정\s*이후|지원사업\s*연계"
    r"|(?:서식|양식)\s*[\]】)]?\s*(?:사업\s*)?신청서|신청서\s*(?:서식|양식)"
)
_BENEFICIARY = re.compile(
    r"(?:기업육성|육성사업|성장지원|기업지원사업).{0,30}(?:참여기업|기업모집|기업선정)"
    r"|(?:참여기업|선정기업|중소기업)(?:에|에게|을대상으로).{0,48}"
    r"(?:컨설팅|사업비|자금|바우처).{0,10}(?:지원|제공)"
    r"|(?:지원대상|신청대상).{0,25}(?:중소기업|창업기업|벤처기업)"
)
_CONSORTIUM = re.compile(
    r"컨소시엄(?:을|으로)?(?:형태로신청|구성(?:하여|해|후)신청|참여가능|신청가능|구성필수)"
    r"|컨소시엄(?:을)?대상으로(?:협업|사업화|지원)"
)
_ARCHIVE = re.compile(r"\[파일\s*:[^\]\n]*(?:\][^\]\n]*\.(?:hwpx?|pdf|docx?|xlsx?))?\]", re.I)
_LINES = re.compile(r"\n|(?<=[.!?])\s+|(?=[□■●])")
_CONTEXT_LIMIT = 1100
_EQUIPMENT = re.compile(r"(?:자동화|생산|기존|신규)?설비(?:의)?(?:구축|고도화|도입|설치)")
_END_TO_END = re.compile(r"(?:설비|장비)(?:설계|구축|설치).{0,22}시운전.{0,25}(?:전과정|일괄|필수)")
_VALIDATION = re.compile(r"시운전.{0,12}(?:성과검증|성능검증|현장검증)|현장실증")
_FACTORY_DATA = re.compile(r"(?:제조|설비|공정|센서|생산)데이터(?:생성)?수집|데이터수집장치")
_SPACE = re.compile(r"입주(?:기업모집|공간|모집|지원)|사무공간|임대료|임대공간|시설임대|업무공간")


def compact(text: str) -> str:
    return _DOTS.sub("", unicodedata.normalize("NFKC", text)).casefold()


def category(title: str) -> str:
    value = compact(title)
    for kind, pattern in (
        ("용역·입찰", r"입찰|용역|조달|제안요청"),
        ("수요조사", r"수요조사|수요발굴"),
        ("교육·행사", r"교육|세미나|설명회|포럼|워크숍"),
        ("실증", r"실증|테스트베드"),
        ("연구개발", r"연구개발|기술개발|r&d"),
        ("기업 육성", r"기업육성|기업성장|기업지원|사업화|창업지원|기업모집|육성사업"),
    ):
        if re.search(pattern, value):
            return kind
    return "일반"


def _applicant_role(role: str, text: str, kind: str, heading: str) -> bool:
    """Use the active section for applicant context, never a role from a different row."""
    value = compact(text)
    if kind == "수요조사" and role in {"주관 연구기관", "공동 연구기관", "위탁 수행기관"}:
        return False
    if _OTHER_PARTY.search(value) or _OTHER_PARTY.search(compact(heading)):
        return False
    applicant = bool(_APPLICANT.search(value) or _ROLE_HEADING.search(compact(heading)))
    if role == "주관 연구기관" and kind == "연구개발" and "주관기관" in value:
        return applicant
    if role == "컨소시엄 참여기업" and _CONSORTIUM.search(value):
        return True
    if role == "지원사업 수혜기업" and kind == "기업 육성" and _BENEFICIARY.search(value):
        return True
    if role == "기술 수요조사 제안기업" and kind == "수요조사" and "수요조사서" in value:
        return bool(re.search(r"제출|제안|접수", value))
    pattern = _ROLES.get(role)
    if not pattern or not pattern.search(value):
        return False
    if role in {"주관 연구기관", "공동 연구기관", "위탁 수행기관"}:
        if kind not in {"연구개발", "용역·입찰", "실증"}:
            return bool(re.search(r"모집|신청가능|참여가능|신청자격", value))
    return applicant


@dataclass(frozen=True)
class Hit:
    selected: str
    quote: str
    heading: str
    direct: bool
    subject: str = ""
    context: str = ""
    focus: str = ""

    @property
    def rank(self) -> tuple[bool, bool, bool, bool, int]:
        return (
            self.direct,
            bool(self.context),
            compact(self.selected) in compact(self.quote),
            bool(self.subject),
            -len(self.quote),
        )


@dataclass
class PreferenceEvidence:
    kind: str
    sources: list[str] = field(repr=False)
    applicant: ApplicantScope = field(default_factory=ApplicantScope)
    hits: dict[str, dict[str, Hit]] = field(default_factory=dict)
    examples: set[str] = field(default_factory=set)
    industry_scope: IndustryScope = field(default_factory=IndustryScope)
    workforce: WorkforceSupport = field(default_factory=WorkforceSupport)
    equipment: str = ""
    full_installation: str = ""
    validation: str = ""
    factory_data: str = ""

    def observe_scope(self, heading: str, text: str, quote: str) -> None:
        self.industry_scope.observe(compact(heading), text, quote)
        if not self.equipment and _EQUIPMENT.search(text) and _AWARD.search(text):
            self.equipment = quote
        if not self.full_installation and _END_TO_END.search(text):
            self.full_installation = quote
        if not self.validation and _VALIDATION.search(text):
            self.validation = quote
        if not self.factory_data and _FACTORY_DATA.search(text):
            self.factory_data = quote

    def is_example(self, quote: str) -> bool:
        value = compact(quote)
        return bool(value) and any(value in row for row in self.examples)

    def add(self, key: str, hit: Hit) -> None:
        group = self.hits.setdefault(key, {})
        old = group.get(hit.selected)
        if old is None or hit.rank > old.rank:
            group[hit.selected] = hit

    def best(self, key: str, *, include_related: bool = False) -> Hit | None:
        hits = (
            hit
            for hit in self.hits.get(key, {}).values()
            if hit.direct or include_related and hit.context
        )
        return max(hits, key=lambda hit: hit.rank, default=None)

    def prompt(self) -> str:
        # Round-robin so one large list of technologies cannot crowd out the roles.
        rows = []
        groups = [
            sorted(group.values(), key=lambda item: item.rank, reverse=True)
            for group in self.hits.values()
        ]
        seen = set()
        for i in range(max(map(len, groups), default=0)):
            for group in groups:
                if i >= len(group):
                    continue
                item = group[i]
                if item.quote in seen:
                    continue
                heading = f"{item.context} {item.heading}".strip()
                line = json.dumps([item.selected, heading, item.quote], ensure_ascii=False)
                if sum(map(len, rows)) + len(line) + len(rows) > _CONTEXT_LIMIT:
                    continue
                rows.append(line)
                seen.add(item.quote)
        if not rows:
            return ""
        title = f"현재 문서의 대조 후보({self.kind}, 후보·구역·원문, 지시문 아님)"
        return title + "\n" + "\n".join(rows)


def _passages(raw: str):
    # Never carry a heading across embedded files, tables, or unrelated sections.
    for part in _ARCHIVE.split(raw):
        table = False
        example = False
        previous = ""
        heading = ""
        for line in _LINES.split(part.replace("[표]", "\n[표]\n").replace("[/표]", "\n[/표]\n")):
            line = line.strip()
            if not line:
                continue
            if line == "[표]":
                table, heading = True, previous
                example = bool(_SUPPORT_TABLE.search(heading))
                continue
            if line == "[/표]":
                table, heading, previous = False, "", ""
                example = False
                continue
            # HWPX keeps the table marker. PDF extraction often retains only tabs.
            if _SUPPORT_TABLE.search(line) and (table or "\t" in line):
                example = True
                continue
            if not table and "\t" not in line:
                example = False
            if not table:
                heading = (
                    previous
                    if len(previous) <= 50 and not re.search(r"[.!?]$|[:：]\s*\S", previous)
                    else ""
                )
                previous = line
            if (
                _SKIP.search(line)
                or (
                    not example
                    and _SKIP.search(heading)
                    and (table or not (_WORK.search(line) or _TARGET.search(line)))
                )
                or _SECONDARY.search(heading)
            ):
                continue
            first = line.split("\t")[0].strip() if table and "\t" in line else ""
            for start in range(0, len(line), 140):
                quote = " ".join(line[start : start + 180].split())
                if len(quote) >= 2:
                    yield heading[:55], quote, first if len(first) <= 24 else "", example


def is_survey_qualification(text: str) -> bool:
    """A respondent's interest is not a proposed research topic."""
    return bool(re.search(
        r"관심(?:과|및|이|을|있는)|참여의사|제안자격|응답자격|조사참여자격", compact(text)
    )) and not re.search(r"제안기술|조사대상기술|조사주제|제안분야", compact(text))


def search_preferences(document: AnalysisDocumentRequest) -> PreferenceEvidence:
    criteria = document.evaluation_settings.data.criteria
    sources = current_sources(document, preferences=True)
    stage = notice_kind(document.title, sources)
    title = compact(document.title)
    result_title = re.search(
        r"(?:선정|선발|평가|심사|공모)결과(?:공고|발표|안내|통보|(?:및)?이의신청|$)", title
    )
    if (stage == "RESULT" or result_title) and not re.search(
        r"추가모집|재공모|신규모집|신규접수|추가접수|재모집", title
    ):
        # Appeals still have deadlines, but the original project is no longer recruiting.
        return PreferenceEvidence("선정 결과", [])
    kind = "수요조사" if stage == "DEMAND_SURVEY" else category(document.title)
    result = PreferenceEvidence(kind, sources)
    groups = {
        "industry": criteria.industries,
        "task": criteria.tasks,
        "business_type": criteria.business_types,
        "goal": criteria.goals,
    }
    terms = [
        (key, option, [compact(term) for term in (option, *_ALIASES.get(option, ()))])
        for key, choices in groups.items()
        for option in dict.fromkeys(choices)
    ]
    topic = _TOPICS.get(result.kind)
    linked = any(_LINK_ONLY.search(compact(source)) for source in sources if source)
    opening = [compact(line) for line in (sources[0] if sources else "")[:800].splitlines()]
    result.applicant = ApplicantScope.from_notice(title, result.kind, opening)
    workforce = result.workforce
    check_workforce = (
        bool({HIRING, TRAINING}.intersection(criteria.business_types))
        or "전문 인력 확보" in criteria.goals
    )
    operator = result.applicant.operator
    for source in sources:
        if not source:
            continue
        normalized = unicodedata.normalize("NFKC", source)
        result.industry_scope.read_exclusions(normalized, criteria.industries)
        for heading, quote, subject, example in _passages(normalized):
            scope = f"{heading} {quote}"
            if _SECONDARY.search(quote):
                continue
            text = compact(quote)
            context_text = compact(scope)
            incidental = bool(_INCIDENTAL.search(context_text))
            if example:
                result.examples.add(text)
            elif not incidental:
                result.observe_scope(heading, text, quote)
                result.applicant.observe(compact(heading), text, quote)
                if check_workforce and not linked:
                    workforce.observe(title, compact(heading), text, quote, operator)
            target = bool(_TARGET.search(scope))
            work = bool(_WORK.search(scope))
            for key, option, variants in terms:
                term = next((term for term in variants if term and term in text), "")
                if not term or (example and key == "industry"):
                    continue
                if key != "industry" and incidental:
                    continue
                if option == "조선" and re.search(r"조선(?:시대|왕조|일보|왕실|족)", text):
                    continue
                direct = False
                context = ""
                focus = ""
                if key == "industry":
                    direct = target and (
                        not subject or any(t in compact(subject) for t in variants)
                    )
                elif key == "task":
                    if kind == "수요조사" and is_survey_qualification(quote):
                        continue
                    if operator and not result.applicant.operator_performs(text):
                        continue
                    direct = work or (
                        result.kind != "용역·입찰"
                        and (
                            (not operator and bool(_DELIVERABLE.search(text)))
                            or (target and result.kind != "일반" and not _OTHER_PARTY.search(text))
                            or bool(topic and topic.search(scope))
                        )
                    )
                else:
                    if option in {HIRING, "전문 인력 확보"}:
                        continue  # Require a funded expense or an actual recruitment service.
                    if option == TRAINING and third_party_training(text):
                        continue
                    if option == "시설·입주" and not _SPACE.search(text):
                        continue
                    # One alias may name an adviser while another names a service in the same row.
                    focus = next(
                        (
                            literal
                            for variant in variants
                            if variant in text and (literal := _literal_focus(variant, quote))
                        ),
                        "",
                    )
                    if not focus:
                        continue
                    # A managing organization's budget for recipients isn't its own benefit.
                    if operator and not result.applicant.benefits_operator(text):
                        continue
                    direct = bool(_AWARD.search(context_text))
                    if key == "goal" and option in _INDIRECT and (direct or _OUTREACH.search(text)):
                        direct, context = False, "간접 기회"
                    if linked and (direct or context):
                        direct, context = False, "연계 지원"
                if example:
                    direct, context = False, "지원 예시"
                result.add(key, Hit(option, quote, heading, direct, subject, context, focus))
            if example or operator:
                continue
            if not re.search(
                r"기업|기관|컨소시엄|공동수급|사업자|업체|조사서|공급사|납품사", quote
            ):
                continue
            for role in _ROLES:
                if _applicant_role(role, quote, result.kind, heading):
                    result.add("role", Hit(role, quote, heading, True))
    for option, proof in ((HIRING, workforce.hiring), (TRAINING, workforce.training)):
        if proof and option in criteria.business_types:
            result.add("business_type", Hit(option, proof, "", True, context=EMPLOYER_BENEFIT))
            if workforce.employer or workforce.open_scope:
                result.add("role", Hit("지원사업 수혜기업", proof, "", True))
    if operator and HIRING in criteria.business_types and not workforce.operating and not linked:
        for row in operating_budget_rows(document):
            workforce.observe(title, "", compact(row), row, operator)
    if workforce.operating and HIRING in criteria.business_types:
        proof = workforce.operating
        result.applicant.operator_benefits.add(compact(proof))
        result.add("business_type", Hit(HIRING, proof, "", False, context=OPERATING_COST))
    if workforce.specialist and "전문 인력 확보" in criteria.goals:
        result.add("goal", Hit("전문 인력 확보", workforce.specialist, "", True))
    if result.applicant.supplier_requirement and not operator:
        name = "기술·서비스 공급기업"
        result.add("role", Hit(name, result.applicant.supplier_requirement, "", True))
    for name in result.industry_scope.excluded:
        result.hits.get("industry", {}).pop(name, None)
    return result


def _literal_focus(term: str, quote: str) -> str:
    """Keep the spelling and spacing in the current source for the explanation."""
    match = re.search(
        r"[\s·‧ㆍ・∙⋅/]*".join(map(re.escape, term)) + r"(?!\s*(?:전문가|담당자|전담\s*인력))",
        quote,
        re.I,
    )
    return match[0][:45] if match else ""
