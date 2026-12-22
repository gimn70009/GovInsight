import re
from datetime import date

from app.domains.analysis.context.evaluation_settings import EvaluationSettingsSnapshot
from app.domains.analysis.schemas.feasibility import FeasibilityEvidence
from app.domains.analysis.schemas.result import (
    Eligibility,
    OpportunityDimension,
    OpportunityDimensionType,
    ScoreComponent,
)
from app.domains.analysis.workflow.notice_insights import sentences

SCORING_POLICY_VERSION = 19


def _sentence(text: str, fallback: str) -> str:
    value = " ".join(text.split()).rstrip(".")
    for suffix, ending in (
        (" 미충족", " 요건을 충족하지 못합니다"),
        (" 충족", " 요건을 충족합니다"),
        (" 확인 필요", " 여부를 확인해야 합니다"),
    ):
        if value.endswith(suffix):
            value = value.removesuffix(suffix) + ending
            break
    complete = list(re.finditer(r"니다(?:\.(?=\s|$)|$)", value))
    return value[: complete[-1].end()].rstrip(".") + "." if complete else fallback


def _component(label: str, fact, scores: dict[str, tuple[int, str]]) -> ScoreComponent:
    points, fallback = scores[fact.status]
    return ScoreComponent(
        label=label,
        score=points,
        maximum=max(score for score, _ in scores.values()),
        description=_sentence(fact.evidence, fallback),
    )


_PARTNER_TERM = (
    r"파트너|컨소시엄|공동\s*(?:신청|참여|(?:연구개발|연구)?기관)|협력\s*(?:기관|사)|협업기관"
)
_GROUP_GAP = re.compile(
    r"(?:필수\s*)?(컨소시엄|협력기관|공동기관|파트너)\s*(구성|확보|참여)"
    r"\s*(?:여부)?(?:는|은|이|가)?\s*(?:확인되지\s*않|미확인)"
)
_PROJECT_GAP = re.compile(
    r"(?P<known>.+(?:보여주지만|있으나|있지만|되었으나|됐지만)),?\s+"
    r"(?P<field>[가-힣a-zA-Z0-9]{2,})\s+(?P<work>[^.,]{1,42}?)\s*"
    r"실적(?:은|이)\s*확인되지\s*않(?:았)?습니다\."
)


_REGISTERED = re.compile(
    r"(?P<projects>[^.]+?)\s*실적(?:이|은)\s*(?:등록(?:되어|돼)\s*)?"
    r"(?:있습니다\.|있으나,?\s*(?P<gap>.+))"
)


def _project_terms(value: str) -> set[str]:
    words = re.findall(r"[가-힣]+|[a-z]+|\d+", value.casefold())
    return {re.sub(r"(?<=[가-힣])[과와]$", "", w) for w in words} - {
        "및", "시스템", "완료", "등록된", "구축", "우리", "회사의", "데이터",
    }


def _capability_reasons(
    technology: ScoreComponent, experience: ScoreComponent, include_unknown: bool
) -> list[str]:
    """Keep named projects and the precise missing activity when both cite the same gap."""
    active = [item.description for item in (technology, experience) if item.score]
    if not technology.score and include_unknown:
        active.append(technology.description)
    if len(active) != 2:
        return active
    first, second = (_REGISTERED.fullmatch(item) for item in active)
    if first and second:
        a, b = (_project_terms(re.sub(r"공정\s+관리", "공정관리", item["projects"]))
                for item in (first, second))
        if len(a & b) >= 3 and (a <= b or b <= a):
            if not first["gap"] and not second["gap"]:
                return [active[1] if a <= b else active[0]]
            if second["gap"] and not first["gap"] and b <= a:
                return [active[0], second["gap"]]
    tech = _PROJECT_GAP.fullmatch(technology.description)
    project = _PROJECT_GAP.fullmatch(experience.description)
    if not tech or not project or tech["field"] != project["field"]:
        return active
    # Do not merge different certification, scope, duration or contract requirements.
    if tech["work"] == project["work"] or (
        project["work"] in {"구축", "시스템 구축", "자동화 구축"}
        and re.fullmatch(r"(?:SI\s*)?(?:설계|설치|시운전|구축|[\s·ㆍ‧])+", tech["work"])
    ):
        return [project["known"] + " " + technology.description[tech.start("field"):]]
    return active


def _preparation_reason(eligibility: str, preparation: str) -> str:
    """Remove only a shared negative clause, keeping the independent requirement."""
    repeated = re.fullmatch(
        r"(?:우리 )?회사가 (이의신청|재심|추가 신청|지원) 대상자인지 확인되지 않아 "
        r"(?:별도 )?절차 적용 여부를 판단할 수 없습니다\.", preparation
    )
    if repeated and re.search(
        repeated[1] + r".*대상자 여부[를가는] (?:확인하지 못|확인되지 않)", eligibility
    ):
        return ""
    first = _GROUP_GAP.search(eligibility)
    second = _GROUP_GAP.search(preparation)
    if not second:
        return preparation
    same = first and first.groups() == second.groups()
    if not first and second.group(2) == "구성":
        same = re.search(
            rf"\d+\s*개(?:사|기관)\s*이상\s*{second[1]}[^.]*"
            r"(?:판단할 자료가 없|미확인|확인되지 않)", eligibility
        )
    if same:
        prefix = preparation[:second.start()]
        suffix = preparation[second.end(2):].lstrip()
        join = re.search(r"(?:동의|제출|신청|가입|등록|확보|준비)([와과]|\s+및)\s*$", prefix)
        if suffix.startswith("여부") and join:
            return prefix[:join.start(1)] + " " + suffix
    return preparation


def score_feasibility(
    evidence: FeasibilityEvidence | None,
    settings: EvaluationSettingsSnapshot,
    eligibility: Eligibility,
    deadline: date | None,
    analysis_date: date,
    *,
    no_action: bool = False,
) -> OpportunityDimension:
    # Old/incomplete runners cannot retain an unverified model-generated score.
    if evidence is None:
        evidence = FeasibilityEvidence.model_validate(
            {
                "eligibility": {
                    "status": "UNKNOWN",
                    "evidence": "신청 조건과 우리 회사 정보를 대조할 근거가 부족합니다.",
                },
                "technology": {
                    "status": "UNKNOWN",
                    "evidence": "보유 기술의 대응 근거를 확인하지 못했습니다.",
                },
                "experience": {
                    "status": "NONE",
                    "evidence": "인정 가능한 완료 실적을 확인하지 못했습니다.",
                },
                "staffing": {
                    "status": "UNKNOWN",
                    "evidence": "투입 가능한 인력을 확인하지 못했습니다.",
                },
                "prerequisites": {
                    "status": "UNKNOWN",
                    "partner": "UNKNOWN",
                    "evidence": "필수 서류와 파트너 조건을 확인하지 못했습니다.",
                },
            }
        )
    facts = evidence.model_copy(deep=True)
    if eligibility == Eligibility.INELIGIBLE:
        facts.eligibility.status = "UNMET"
        if evidence.eligibility.status != "UNMET":
            facts.eligibility.evidence = "공고의 신청 불가 조건이 확인되었습니다."
    elif (
        eligibility == Eligibility.REVIEW_REQUIRED
        and facts.eligibility.status == "CONFIRMED"
        and facts.prerequisites.partner not in {"UNKNOWN", "UNMET"}
    ):
        facts.eligibility.status = "UNKNOWN"
        facts.eligibility.evidence = "신청 자격의 추가 확인이 필요합니다."

    if not any(project.status == "COMPLETED" for project in settings.data.company.projects):
        facts.experience.status = "NONE"
        facts.experience.evidence = "우리 회사 정보에 등록된 완료 실적이 없습니다."

    partner = facts.prerequisites.partner
    if facts.technology.status == "PARTNER" and partner != "CONFIRMED":
        facts.technology.status = "UNKNOWN"
        facts.technology.evidence = "필수 파트너의 확보가 확인되지 않아 기술 보완도 미확인입니다."
    if partner in {"UNKNOWN", "UNMET"} and facts.prerequisites.status == "CONFIRMED":
        facts.prerequisites.status = partner
        facts.prerequisites.evidence = "필수 파트너의 확보가 확인되지 않았습니다."

    days = (deadline - analysis_date).days if deadline is not None else None
    minimum = settings.data.criteria.preparation_days
    expired = days is not None and days < 0
    insufficient = days is not None and minimum is not None and days < minimum
    if no_action:
        readiness, timing = 5, "현재 우리 회사가 준비할 신청이나 제출 절차가 없습니다."
    elif expired:
        readiness, timing = 0, "신청 마감일이 지나 현재 신청할 수 없습니다."
    elif insufficient:
        readiness = 0
        timing = (
            f"마감까지 {days}일로, 설정한 최소 준비 기간 {minimum}일보다 "
            f"{minimum - days}일 부족합니다."
        )
    elif facts.staffing.status == "UNAVAILABLE":
        readiness, timing = 0, "현재 투입 가능한 인력이 없습니다."
    elif days is None:
        readiness, timing = 5, "신청 기한이 정해져야 준비에 쓸 수 있는 기간을 계산할 수 있습니다."
        if minimum:
            timing = f"신청 기한이 불분명해 최소 준비 기간 {minimum}일을 보장하기 어렵습니다."
    elif minimum is None:
        readiness, timing = 5, f"마감까지 {days}일 남았으며 최소 준비 기간은 미설정 상태입니다."
    elif facts.staffing.status == "UNKNOWN":
        readiness = 5
        timing = (
            f"마감까지 {days}일로 최소 준비 기간 {minimum}일을 충족합니다. "
            "실제 투입할 인력은 별도로 확인해야 합니다."
        )
    else:
        readiness = 15
        timing = (
            f"마감까지 {days}일로 최소 준비 기간 {minimum}일을 충족하고 투입 인력이 확인되었습니다."
        )

    staffing_detail = _sentence(facts.staffing.evidence, "")
    if not expired and not no_action and re.search(
        r"\d+\s*명|전담\s*팀|인력\s*배치|투입\s*일정", staffing_detail
    ):
        if facts.staffing.status == "UNKNOWN":
            timing = timing.removesuffix(" 실제 투입할 인력은 별도로 확인해야 합니다.")
        timing += " " + staffing_detail

    items = [
        _component(
            "신청 자격",
            facts.eligibility,
            {
                "CONFIRMED": (30, "신청 자격 요건을 충족합니다."),
                "UNKNOWN": (10, "신청 자격을 추가로 확인해야 합니다."),
                "UNMET": (0, "신청 자격 요건을 충족하지 못합니다."),
            },
        ),
        _component(
            "기술 대응",
            facts.technology,
            {
                "DIRECT": (25, "등록한 기술로 공고의 과업을 직접 수행할 수 있습니다."),
                "MOST": (20, "핵심 과업은 대부분 수행할 수 있으며 일부 보완이 필요합니다."),
                "PARTNER": (15, "확보한 파트너의 기술로 과업을 보완할 수 있습니다."),
                "PARTIAL": (10, "등록된 기술과 실적이 핵심 과업의 일부를 뒷받침합니다."),
                "UNKNOWN": (0, "보유 기술로 과업을 수행할 수 있는지 확인이 필요합니다."),
            },
        ),
        _component(
            "완료 실적",
            facts.experience,
            {
                "VERIFIED": (20, "등록한 완료 실적이 공고의 실적 요건에 부합합니다."),
                "REGISTERED": (10, "등록한 완료 실적의 인정 범위를 확인해야 합니다."),
                "NONE": (0, "요건에 맞는 완료 실적을 확인하지 못했습니다."),
            },
        ),
        ScoreComponent(label="준비 여건", score=readiness, maximum=15, description=timing),
        _component(
            "필수 준비 사항",
            facts.prerequisites,
            {
                "CONFIRMED": (10, "필수 준비 사항을 충족합니다."),
                "UNKNOWN": (5, "필수 준비 사항의 충족 여부를 확인해야 합니다."),
                "UNMET": (0, "필수 준비 사항을 충족하지 못합니다."),
            },
        ),
    ]
    score = sum(item.score for item in items)
    disqualified = (
        expired
        or facts.eligibility.status == "UNMET"
        or facts.prerequisites.status == "UNMET"
        or partner == "UNMET"
    )
    uncertain = facts.eligibility.status == "UNKNOWN" or partner == "UNKNOWN"
    tail = []
    if settings.data.criteria.participation_mode == "SOLO" and partner != "NOT_REQUIRED":
        tail.append("단독 참여 선호와 공동 참여 조건의 조정이 필요합니다.")
    cap = 20 if disqualified else 45 if uncertain else 100
    if partner == "UNKNOWN" and not re.search(
        _PARTNER_TERM, items[0].description + items[4].description
    ):
        tail.append("필수 파트너 요건이 있는지와 해당 시 확보 여부를 확인해야 합니다.")
    # State the decisive conditions once. The score and internal component totals stay separate.
    reasons = [items[0].description]
    if facts.prerequisites.status != "CONFIRMED" or partner == "CONFIRMED":
        reasons.append(_preparation_reason(items[0].description, items[4].description))
    if not no_action:
        reasons.append(timing)
    if not expired and not disqualified:
        for detail in _capability_reasons(items[1], items[2], partner != "UNKNOWN"):
            if len(" ".join([*reasons, detail, *tail])) <= 500:
                reasons.append(detail)
    kept = []
    for sentence in dict.fromkeys(sentences(" ".join([*reasons, *tail]))):
        if len(" ".join([*kept, sentence])) <= 500:
            kept.append(sentence)
    return OpportunityDimension(
        type=OpportunityDimensionType.FEASIBILITY,
        score=min(score, cap),
        reason=" ".join(kept),
        breakdown=items,
    )
