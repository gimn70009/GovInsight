"""Resolve simple, mandatory applicant conditions against the saved profile."""

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal

from app.domains.analysis.context.evaluation_settings import (
    COMPANY_TYPES,
    KST,
    RegisteredCompany,
    certificate_status,
    completed_years,
)
from app.domains.analysis.schemas.feasibility import FeasibilityEvidence, ProfileCheck
from app.domains.analysis.schemas.request import AnalysisDocumentRequest
from app.domains.analysis.schemas.result import AnalysisDraft, Eligibility, OpportunityDimensionType
from app.domains.analysis.workflow.deadlines import resolve_application_deadline
from app.domains.analysis.workflow.notice_insights import (
    insert_detail,
    sentences,
    without_sentences,
)

# Compare whole names only. A research department, a related industry or a
# different certification grade must never satisfy a lab/certificate requirement.
_NAMES = {
    "기업부설연구소인정서": "기업부설연구소",
    "기업부설연구소인증서": "기업부설연구소",
    "벤처기업확인서": "벤처기업",
    "이노비즈": "기술혁신형중소기업",
    "innobiz": "기술혁신형중소기업",
    "inno-biz": "기술혁신형중소기업",
    "기술혁신형중소기업확인서": "기술혁신형중소기업",
    "기술혁신형중소기업(inno-biz)확인서": "기술혁신형중소기업",
}
_AGE = re.compile(r"(?:업력|설립(?:후)?|창업(?:후)?)만?(\d{1,3})년(이상|이하|미만|초과|이내)")
_SIZES = {"중소기업", "중견기업", "대기업"}
_SIZE_GROUP = re.compile(r"(?:중소|중견|대)(?:기업)?(?:[·,/]|또는|혹은)(?:중소|중견|대)기업")
_SEPARATORS = str.maketrans("․ㆍ•∙・", "·····")


@dataclass(frozen=True)
class Finding:
    status: Literal["CONFIRMED", "UNKNOWN", "UNMET"]
    detail: str
    label: str
    registered: str = ""
    validity: str = ""


def _compact(value: str) -> str:
    return "".join(value.casefold().split()).translate(_SEPARATORS)


def allowed_sizes(term: str) -> set[str]:
    key = _compact(term)
    if key in _SIZES:
        return {key}
    if _SIZE_GROUP.fullmatch(key):
        return {part.removesuffix("기업") + "기업" for part in re.split(r"[·,/]|또는|혹은", key)}
    return set()


def _name(value: str) -> str:
    key = _compact(value)
    return _NAMES.get(key, key)


def _age(company: RegisteredCompany, term: str, day: date) -> Finding:
    start = company.established_on
    match = _AGE.fullmatch(_compact(term))
    if not match or not start or start > day:
        return Finding("UNKNOWN", "등록 설립일과 업력 산정 기준의 대조가 필요합니다.", "업력")
    years = completed_years(start, day)
    limit, operator = match.groups()
    # An upper bound of three years ends on the anniversary, not a year later.
    actual = (day.year - start.year, day.month, day.day)
    boundary = (int(limit), start.month, start.day)
    meets = {
        "이상": actual >= boundary,
        "미만": actual < boundary,
        "초과": actual > boundary,
        "이하": actual <= boundary,
        "이내": actual <= boundary,
    }[operator]
    result = "충족합니다" if meets else "충족하지 못합니다"
    return Finding(
        "CONFIRMED" if meets else "UNMET",
        f"{start} 설립으로 {day} 기준 만 {years}년이며 {limit}년 {operator} 요건을 {result}.",
        f"업력 {limit}년 {operator}",
    )


def resolve_profile_check(
    company: RegisteredCompany, check: ProfileCheck, day: date | None
) -> Finding:
    term = " ".join(check.requirement.split())
    if check.kind == "TYPE":
        actual = COMPANY_TYPES.get(company.type)
        allowed = allowed_sizes(term)
        if actual and (_compact(actual) == _compact(term) or actual in allowed):
            detail = (
                f"회사는 {actual}으로 등록돼 있어 ‘{term}’ 요건을 충족합니다."
                if len(allowed) > 1
                else f"회사는 {actual}으로 등록돼 있어 기업 유형 요건을 충족합니다."
            )
            return Finding("CONFIRMED", detail, term, registered=actual)
        # Only these three size categories are mutually exclusive.
        if actual in _SIZES and allowed:
            return Finding("UNMET", f"등록 유형은 {actual}으로 ‘{term}’ 요건과 다릅니다.", term)
        if (
            "중소기업" in allowed
            and day
            and any(
                _compact(cert.name) == "중소기업확인서" and certificate_status(cert, day) == "HELD"
                for cert in company.certifications
            )
        ):
            return Finding("CONFIRMED", "중소기업확인서 보유로 중소기업 요건을 충족합니다.", term,
                           registered="중소기업확인서")
        return Finding("UNKNOWN", f"등록 유형만으로 ‘{term}’ 해당 여부를 알 수 없습니다.", term)

    if day is None:
        return Finding("UNKNOWN", f"‘{term}’에 적용할 기준일이 확인되지 않았습니다.", term)
    if check.kind == "AGE":
        return _age(company, term, day)
    matches = [c for c in company.certifications if _name(c.name) == _name(term)]
    for cert in sorted(matches, key=lambda c: c.expires_on or date.min, reverse=True):
        if certificate_status(cert, day) != "HELD":
            continue
        name = " ".join(cert.name.split())
        if check.basis != "TODAY" and not cert.expires_on:
            return Finding(
                "UNKNOWN",
                f"‘{name}’ 보유는 등록됐으며 {day} 기준 유효 여부만 확인이 필요합니다.",
                term,
                registered=name,
                validity=f"‘{name}’의 {day} 기준 유효 여부는 확인이 필요합니다.",
            )
        expiry = f" 유효기한은 {cert.expires_on}입니다." if cert.expires_on else ""
        return Finding(
            "CONFIRMED", f"‘{name}’ 보유로 해당 요건을 충족합니다.{expiry}", term,
            registered=name, validity=f"‘{name}’의{expiry}" if expiry else "",
        )
    if matches and all(certificate_status(c, day) == "EXPIRED" for c in matches):
        return Finding(
            "UNKNOWN", f"‘{term}’ 등록 건은 {day} 기준 만료되어 갱신 여부가 미확인입니다.", term
        )
    return Finding("UNKNOWN", f"‘{term}’ 보유 여부는 우리 회사 정보에서 확인되지 않습니다.", term)


_PARTNER = r"(?:공동(?:연구개발|연구|참여)?기관|컨소시엄|공동참여)"
_OPTIONAL = re.compile(
    _PARTNER + r"(?:참여|구성)?(?:은|는|이|가|:)?\(?선택(?!(?:사항)?(?:이아|불가))"
)
# "공동기관별 PDF ... 제출 필수" describes documents, not mandatory participation.
_REQUIRED = re.compile(
    _PARTNER + r"(?:으로|은|는|이|가|:|-)?(?:참여|구성)?(?:은|는|이|가|을|를)?"
    r"(?:최소)?(?:\d+개?(?:기관|사)?이상)?\(?"
    r"(?:필수(?!가?아|서류|제출)|의무(?:참여|구성)|참여해야|참여하여야|구성해야)"
)


def optional_participation(summary: str, sources: list[str]) -> bool:
    """Require agreement between the role summary and an explicit source clause."""
    text = _compact(summary)
    if not _OPTIONAL.search(text) or re.search(r"필수(?!가?아)|의무", text):
        return False
    return any(_OPTIONAL.search(s) for s in sources) and not any(
        _REQUIRED.search(s) for s in sources
    )


def _reconcile_partner(
    draft: AnalysisDraft, facts: FeasibilityEvidence, sources: list[str]
) -> bool:
    prep = facts.prerequisites
    summary = draft.comparison_summary.required_partner
    if optional_participation(summary, sources):
        prep.partner = "NOT_REQUIRED"
        # A separate missing document or procedure must keep its own status.
        if re.fullmatch(
            _PARTNER + r"(?:참여|구성|확보|의|여부|가|이|는|은|를|을)*"
            r"(?:미확인|확인되지않았|확인할수없|확인필요|없)(?:습니다|입니다)?\.?",
            _compact(prep.evidence),
        ):
            prep.status = "CONFIRMED"
            prep.evidence = "공동 참여는 선택 사항입니다."
        return True
    if (
        prep.partner == "NOT_REQUIRED"
        and _REQUIRED.search(_compact(summary))
        and any(_REQUIRED.search(s) for s in sources)
    ):
        prep.partner = "UNKNOWN"
    return False


@dataclass(frozen=True)
class InvestmentExample:
    limit: Decimal
    rate: int

    @property
    def minimum(self) -> Decimal:
        return self.limit * self.rate / 100

    def sentence(self, *, include_rate: bool) -> str:
        basis = f"신청액의 {self.rate}%인 " if include_rate else ""
        return (
            f"예를 들어 정부지원연구개발비를 한도인 {self.limit:f}억 원으로 신청하면 "
            f"{basis}최소 {self.minimum:f}억 원의 투자유치 실적이 인정돼야 합니다."
        )


def investment_example(support: str, sources: list[str]) -> InvestmentExample | None:
    """Use a single, source-backed grant cap and its explicitly linked investment rate."""
    cap = re.compile(r"과제(?:별|당)(?:정부지원연구개발비)?(?:최대)?(\d+(?:\.\d+)?)억원")
    ratio = re.compile(r"투자유치금액\)?(?:\d단계)?신청정부지원연구개발비의(\d{1,3})%이상")
    limits = set(cap.findall(_compact(support)))
    if len(limits) != 1:
        return None
    limit = limits.pop()
    rates = {rate for source in sources for rate in ratio.findall(source)}
    raw_cap = re.compile(cap.pattern + r"(?:이내|한도|까지)")
    caps = {amount for source in sources for amount in raw_cap.findall(source)}
    if len(rates) != 1 or caps != {limit}:
        return None
    return InvestmentExample(Decimal(limit), int(rates.pop()))


_QUALIFICATION = re.compile(
    r"신청자격|신청요건|기업유형|업력|신청주체|주관기관|지원대상|자격요건"
    r"|보유로해당요건|기준유효여부"
)
_INVESTMENT = re.compile(r"투자유치|투자금|투자액|투자계약|투자실적")
_UNCERTAIN = re.compile(r"미확인|불분명|확인되지|확인할수없|알수없|판단할수없|충족하지|미충족")


def _missing_detail(finding: Finding, narrative: list[str]) -> str:
    """A notice requirement alone does not establish that the company meets it."""
    detail = finding.detail
    if not detail or _compact(detail) in "".join(narrative):
        return ""
    term = _compact(finding.label)
    if not finding.registered:
        if term.startswith("업력") and "설립으로" in detail:
            dates = re.findall(r"\d{4}-\d{2}-\d{2}", detail)
            if any(
                term.removeprefix("업력") in line and all(day in line for day in dates)
                and ("충족하지못" if finding.status == "UNMET" else "충족합니다") in line
                for line in narrative
            ):
                return ""
        if finding.status == "UNKNOWN" and "보유 여부는" in detail and any(
            term in line and "보유" in line and _UNCERTAIN.search(line) for line in narrative
        ):
            return ""
        return detail

    name = _compact(finding.registered)
    # A separate unresolved condition after "하지만" must not erase a positive match.
    clauses = (clause for line in narrative for clause in re.split(r"지만,?|으나,?|반면,?", line))
    for line in clauses:
        if name not in line and _name(finding.registered) not in line:
            continue
        if _UNCERTAIN.search(line) or re.search(
            r"공동(?:연구개발)?기관|협력사|보유해야|등록해야|필수입니다"
            r"|신청하려면|보유하지|등록되지", line
        ):
            continue
        if not re.search(r"우리회사|회사는|회사가|당사|등록돼|등록되|등록했|등록한", line):
            continue
        if not (
            re.search(r"등록|보유|충족|부합|해당합니다", line) or line.endswith(name + "입니다.")
        ):
            continue
        if not finding.validity:
            return ""
        day = re.search(r"\d{4}-\d{2}-\d{2}", finding.validity)
        if day and any(day[0] in s and "유효" in s and (term in s or name in s) for s in narrative):
            return ""
        return finding.validity
    return detail


def _add_investment_example(
    body: str, prior: list[str], example: InvestmentExample | None,
) -> str:
    if not example:
        return body
    amounts = re.compile(r"(\d+(?:\.\d+)?)억")
    expected = [example.limit, example.minimum]
    investments = [s for s in sentences(body) if _INVESTMENT.search(_compact(s))]
    for line in prior + [_compact(s) for s in investments]:
        if "신청" in line and _INVESTMENT.search(line):
            if [Decimal(n) for n in amounts.findall(line)] == expected:
                return body
    rate = re.compile(rf"(?<![\d.]){example.rate}%")
    anchor = next((s for s in investments if rate.search(_compact(s))), None)
    detail = example.sentence(include_rate=anchor is None)
    if not anchor:
        anchor = next((s for s in investments if "신청" in s), next(iter(investments), None))
    return insert_detail(body, detail, anchor)


def _stale_claim(text: str, confirmed: list[Finding], optional: bool) -> bool:
    # Only replace standalone claims. Keep mixed conditions, exceptions and dates.
    if optional and re.fullmatch(
        r"(?:필수)?" + _PARTNER + r"(?:의)?(?:확보|참여)(?:여부)?(?:는|가|를)?"
        r"(?:미확인입니다|확인되지않았습니다|확인해야합니다|필수입니다)\.", text,
    ):
        return True
    for finding in confirmed:
        if re.fullmatch(
            r"(?:회사|당사|등록유형만으로|(?:현재)?(?:우리)?회사(?:정보|프로필)에서)?(?:는|의|가)?[‘']?"
            + re.escape(_compact(finding.label))
            + r"[’']?(?:인정서)?(?:보유|해당|판정에필요한)?(?:여부|기준일)?"
            r"(?:는|가|를|이|은)?(?:알수없습니다|불분명합니다|확인되지않습니다|"
            r"확인되지않았습니다|확인할수없습니다|추가확인이필요합니다|미확인입니다)\.",
            text,
        ):
            return True
    return False


def _compose_insights(
    draft: AnalysisDraft,
    findings: list[Finding],
    optional: bool,
    sources: list[str],
    today: date,
    deadline: date | None,
) -> None:
    sections = {section.title: section for section in draft.proposal.sections}
    target = sections.get("이 공고에서 중요하게 볼 점")
    if target is None or (deadline and deadline < today):
        return
    first = sections.get("우리 회사와 연결되는 부분")
    body = target.body
    prior = [_compact(s) for s in sentences(first.body)] if first else []
    confirmed = []
    for finding in sorted(findings, key=lambda f: f.status == "CONFIRMED"):
        if not finding.detail:
            continue
        lines = sentences(body)
        narrative = prior + [_compact(s) for s in lines]
        detail = _missing_detail(finding, narrative)
        if detail:
            # Prefer the exact subject, then the paragraph discussing applicant conditions.
            subject = _name(finding.registered or finding.label)
            anchor = next((s for s in lines if subject in _compact(s)), None)
            if not anchor:
                anchor = next(
                    (s for s in reversed(lines) if _QUALIFICATION.search(_compact(s))), None
                )
            edited = insert_detail(body, detail, anchor)
            if edited == body and detail not in body:
                continue
            body = edited
        if finding.status == "CONFIRMED":
            confirmed.append(finding)

    lines = sentences(body)
    if optional and not any(
        _OPTIONAL.search(s) or re.search(_PARTNER + r".{0,60}(?:선택적|필수(?:가|는)?아닙)", s)
        for s in prior + [_compact(s) for s in lines]
    ):
        anchor = next((s for s in lines if re.search(_PARTNER, _compact(s))), None)
        body = insert_detail(body, "공동연구개발기관 참여는 선택 사항입니다.", anchor)

    example = investment_example(draft.comparison_summary.support_scale, sources)
    body = _add_investment_example(body, prior, example)

    def obsolete(sentence: str) -> bool:
        return _stale_claim(_compact(sentence), confirmed, optional)

    target.body = without_sentences(body, obsolete)
    if first:
        first.body = without_sentences(first.body, obsolete)


def apply_profile_checks(
    document: AnalysisDocumentRequest,
    draft: AnalysisDraft,
    feasibility: FeasibilityEvidence,
    analysis_date: date,
) -> None:
    """Combine local checks with the model's judgment on all remaining conditions."""
    evidence = feasibility.eligibility
    settings = document.evaluation_settings
    if not settings:
        return
    sources = [_compact(document.content_text or "")]
    sources.extend(_compact(item.extracted_text or "") for item in document.attachments)
    optional = _reconcile_partner(draft, feasibility, sources)
    if not settings.revision:
        return
    urgency = next(
        d for d in draft.opportunity.dimensions if d.type == OpportunityDimensionType.URGENCY
    )
    published = document.published_at
    if published and published.tzinfo:
        published = published.astimezone(KST)
    dates = {
        "TODAY": analysis_date,
        "PUBLISHED": published.date() if published else None,
        "DEADLINE": resolve_application_deadline(
            draft.comparison_summary.application_deadline,
            urgency.reason,
        ),
    }
    findings = []
    for check in evidence.checks:
        if check.scope != "REQUIRED":
            continue
        term = _compact(check.requirement)
        if not term or not any(term in source for source in sources):
            finding = Finding("UNKNOWN", "", "신청 조건 원문")
        else:
            finding = resolve_profile_check(settings.data.company, check, dates[check.basis])
        if finding not in findings:
            findings.append(finding)

    for status in ("UNMET", "UNKNOWN", "CONFIRMED"):
        if evidence.status == status and status != "CONFIRMED":
            break  # Keep the named residual blocker rather than replacing it with a generic reason.
        labels = [item.label for item in findings if item.status == status]
        if labels:
            evidence.status = status
            outcome = {"UNMET": "미충족", "UNKNOWN": "확인 필요", "CONFIRMED": "충족"}[status]
            names = "·".join(labels)
            if len(names) > 31:
                names = f"신청 조건 {len(labels)}건"
            evidence.evidence = f"{names} {outcome}"
            break

    prerequisites = feasibility.prerequisites
    if evidence.status == "UNMET" or prerequisites.partner == "UNMET":
        draft.eligibility = Eligibility.INELIGIBLE
    elif draft.eligibility != Eligibility.INELIGIBLE:
        if evidence.status == "UNKNOWN" or prerequisites.partner == "UNKNOWN":
            draft.eligibility = Eligibility.REVIEW_REQUIRED
        elif (findings or optional) and prerequisites.status != "UNMET":
            draft.eligibility = Eligibility.ELIGIBLE
    _compose_insights(draft, findings, optional, sources, analysis_date, dates["DEADLINE"])
