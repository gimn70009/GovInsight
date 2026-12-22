"""Compare the applicant's work and benefits with its registered capabilities."""

import re

from app.domains.analysis.context.evaluation_settings import EvaluationSettingsSnapshot
from app.domains.analysis.schemas.feasibility import (
    ConfiguredOpportunityAssessment,
    FeasibilityEvidence,
    TechnologyEvidence,
)
from app.domains.analysis.schemas.result import ScoreComponent
from app.domains.analysis.workflow.preference_evidence import PreferenceEvidence, compact

_SUPPLIER = "기술·서비스 공급기업"
_ADOPTER = "기술 도입·수요기업"
_EXCLUSIVE = {
    _SUPPLIER: re.compile(r"(?:도입|수요|수혜)기업(?:에게만|에만|만|전용|대상혜택)"),
    _ADOPTER: re.compile(r"공급기업(?:에게만|에만|만|전용|대상혜택)"),
    "지원사업 수혜기업": re.compile(r"(?:공급기업|운영기관|주관기관)(?:에게만|에만|만|전용)"),
}
_EQUIPMENT = re.compile(r"(?:설비|장비|자동화시스템)(?:의)?(?:구축|도입|구입|설치|고도화|교체)")
_PRODUCT = re.compile(
    r"사업화|제품화|상용화|시장출시|시장진입|제품출시|시제품(?:제작|개발)|양산전환"
)
_COMMERCIALIZATION = re.compile(
    r"(?:기술|연구성과|제품)(?:의)?사업화(?!홍보|성과홍보|사례|설명회|전시)|"
    r"사업화(?:기획|전략수립|기술개발|실증)|사업화(?:를)?위한(?:실증|시제품)|"
    r"제품화|상용화|시장출시|제품출시|시제품(?:제작|개발)|양산전환|기술이전"
)
_TECH_TOPIC = re.compile(
    r"기술교육|기술훈련|기술실습|인공지능|(?<![a-z])ai(?![a-z])|데이터분석|"
    r"프로그래밍|소프트웨어|코딩|자동화|로봇|제어장치|장비운용|설비운용"
)
_COURSE = re.compile(r"교육|훈련|실습|강의|커리큘럼|연수")
_SPACE = re.compile(
    r"입주(?!기업)|입주기업(?:을)?(?:신규)?모집|공간|임대|임차|사업장제공|사무실"
)
_DATA_PROJECT = re.compile(
    r"(?:장비|생산|공정|설비|제조).{0,65}(?:모니터링|관제|로그분석|데이터수집|데이터통합)"
)


def matched_role(
    facts: ConfiguredOpportunityAssessment, choices: list[str], evidence: PreferenceEvidence
) -> str:
    if evidence.applicant.operator:
        return ""
    found = evidence.hits.get("role", {})
    model = facts.role
    if model.status == "DIRECT" and model.selected in choices and model.selected in found:
        return model.selected
    return next((choice for choice in choices if choice in found), "")


def other_party_benefit(role: str, quote: str) -> bool:
    """Reject a benefit expressly reserved to the counterparty, even in a model quote."""
    if role in {"공동 연구기관", "위탁 수행기관"}:
        return bool(re.search(r"주관(?:연구개발|연구)?기관(?:만|에만|에게만)", compact(quote)))
    return role in _EXCLUSIVE and bool(_EXCLUSIVE[role].search(compact(quote)))


def _specialist_proven(settings: EvaluationSettingsSnapshot, specialty: str) -> bool:
    company = settings.data.company
    sources = [company.description, *company.technologies]
    sources.extend(
        p.title + " " + p.description for p in company.projects if p.status == "COMPLETED"
    )
    required = re.compile(
        re.escape(specialty)
        + r"(?:자동화)?(?:si(?:기업|업체)?|시스템(?:설계)?(?:구축|통합|설치)|솔루션보유)"
    )
    return any(
        required.search(compact(text))
        and not re.search(r"미보유|미수행|수행불가|경험없|경험이없|추진예정", compact(text))
        for text in sources
    )


def generic_training(settings: EvaluationSettingsSnapshot, selected: str, quote: str) -> bool:
    """A program level or a mentoring format does not identify the subject taught."""
    if selected != "기술 교육":
        return False
    topics = settings.data.company.technologies
    for part in re.split(r"[∙•;。\n]|[.]\s", quote):
        clause = compact(part)
        if _COURSE.search(clause) and (
            _TECH_TOPIC.search(clause)
            or any(compact(name) in clause for name in topics if name != "기술 교육")
        ):
            return False
    return True


def applicant_task(
    settings: EvaluationSettingsSnapshot,
    evidence: PreferenceEvidence,
    role: str,
    task: ScoreComponent,
    selected: str,
) -> ScoreComponent:
    scope = evidence.applicant
    quote = compact(task.quote)
    if scope.operator and not scope.operator_performs(quote):
        return ScoreComponent(
            label="기술·과업",
            score=0,
            maximum=40,
            description="참여기업 지원 항목만으로는 직접 맡을 기술 과업이 분명하지 않습니다.",
        )
    if selected == "기술 사업화" and task.score and not _COMMERCIALIZATION.search(quote):
        return ScoreComponent(
            label="기술·과업",
            score=0,
            maximum=40,
            description=(
                "판로 홍보 활동만으로는 기술 사업화 과업과 직접 연결되지 않습니다."
                if re.search(r"홍보|전시|광고|판로|마케팅", quote)
                else "원문에서 기술을 제품화하거나 상용화하는 과업은 확인되지 않습니다."
            ),
        )
    if role != _SUPPLIER:
        return task
    if scope.external_consulting and "컨설팅" in quote and "공급기업" not in quote:
        return ScoreComponent(
            label="기술·과업",
            score=0,
            maximum=40,
            description="별도 기관이 제공하는 컨설팅은 공급기업의 수행 업무에 포함되지 않습니다.",
        )
    if task.score and scope.specialty and not _specialist_proven(settings, scope.specialty):
        name = next((t for t in settings.data.criteria.tasks if compact(t) in quote), None)
        part = f"‘{name}’ 과업은" if name else "관심 과업은"
        return ScoreComponent(
            label="기술·과업",
            score=20,
            maximum=40,
            quote=task.quote,
            description=(
                f"{part} 일부 맞지만 공급기업은 "
                f"{scope.specialty} 시스템 전체를 구축할 역량이 필요합니다."
            ),
        )
    return task


def align_technology(
    settings: EvaluationSettingsSnapshot,
    facts: ConfiguredOpportunityAssessment,
    evidence: PreferenceEvidence,
) -> FeasibilityEvidence:
    """Credit a proven part of a turnkey job without inferring hardware delivery from software."""
    result = facts.feasibility.model_copy(deep=True)
    company = settings.data.company
    completed = [p for p in company.projects if p.status == "COMPLETED"]
    if not settings.revision or not (company.technologies or completed):
        return result
    if (
        evidence.applicant.operator
        and result.technology.status == "PARTIAL"
        and generic_training(settings, facts.task.selected, facts.task.quote)
        and not evidence.best("task")
    ):
        result.technology = TechnologyEvidence(
            status="UNKNOWN",
            evidence="일반 교육을 운영하는 데 등록 기술을 어떻게 활용할지 확인되지 않습니다.",
        )
    if matched_role(facts, settings.data.criteria.roles, evidence) != _SUPPLIER:
        return result
    if result.technology.status == "PARTNER" and result.prerequisites.partner == "CONFIRMED":
        return result
    specialty = evidence.applicant.specialty
    if specialty and not _specialist_proven(settings, specialty):
        if result.technology.status in {"DIRECT", "MOST"}:
            related = any(
                h.direct
                and h.selected in company.technologies
                and not (evidence.applicant.external_consulting and "컨설팅" in h.quote)
                for h in evidence.hits.get("task", {}).values()
            )
            result.technology = TechnologyEvidence(
                status="PARTIAL" if related else "UNKNOWN",
                evidence=(
                    f"공급기업에 필요한 {specialty} 시스템 구축 역량은 "
                    "등록된 기술과 완료 실적에서 확인되지 않습니다."
                ),
            )
        return result
    if not (evidence.full_installation and evidence.factory_data):
        return result
    projects = [compact(p.title + " " + p.description) for p in completed]
    if any(
        _EQUIPMENT.search(p) and "시운전" in p for p in [compact(company.description), *projects]
    ):
        return result
    project = next(
        (p for p, text in zip(completed, projects, strict=True) if _DATA_PROJECT.search(text)), None
    )
    if project and any(
        skill in company.technologies for skill in ("시스템 통합", "데이터 수집", "데이터 분석")
    ):
        result.technology = TechnologyEvidence(
            status="PARTIAL",
            evidence="설비 데이터 수집·연계에 제조 시스템 구축 경험을 활용할 수 있습니다. "
            "설비 구축부터 시운전까지 수행할 역량은 별도 확인이 필요합니다.",
        )
        if result.experience.status == "REGISTERED" and re.search(
            r"설비|제조|모니터링", result.experience.evidence
        ):
            if len(project.title) <= 42:
                result.experience.evidence = f"등록된 관련 완료 실적은 ‘{project.title}’입니다."
    elif result.technology.status in {"MOST", "DIRECT"}:
        result.technology = TechnologyEvidence(
            status="UNKNOWN",
            evidence="설비 구축과 시운전을 포함한 수행 역량은 확인이 필요합니다.",
        )
    return result


def role_value(
    role: str,
    evidence: PreferenceEvidence,
    goals: list[str],
    business: ScoreComponent,
    goal: ScoreComponent,
    business_name: str,
    goal_name: str,
) -> tuple[ScoreComponent, ScoreComponent]:
    scope = evidence.applicant
    if scope.operator:
        if not scope.benefits_operator(compact(business.quote)):
            business = ScoreComponent(
                label="사업 유형",
                score=0,
                maximum=30,
                description=(
                    f"{scope.operator}이 참여기업에 제공하는 지원은 "
                    "우리 회사가 받는 혜택에 포함되지 않습니다."
                ),
            )
        if not scope.benefits_operator(compact(goal.quote)):
            goal = ScoreComponent(
                label="기대 성과",
                score=0,
                maximum=70,
                description="사업을 운영하면서 우리 회사가 희망하는 성과를 얻을 근거는 부족합니다.",
            )
        return business, goal
    support = compact(business.quote)
    equipment = _EQUIPMENT.search(support) or evidence.equipment
    if business_name == "사업화·제품화" and equipment and not _PRODUCT.search(support):
        business = ScoreComponent(
            label="사업 유형",
            score=0,
            maximum=30,
            description="설비 구축 지원만으로는 제품 출시나 사업화 지원에 해당하지 않습니다.",
        )
    elif business_name == "시설·입주" and not _SPACE.search(support) and (
        equipment or "입주기업" in support
    ):
        business = ScoreComponent(
            label="사업 유형",
            score=0,
            maximum=30,
            description=(
                "기존 입주기업이 받는 지원은 우리 회사의 신규 입주 지원에 해당하지 않습니다."
                if "입주기업" in support
                else "이 사업은 생산설비 구축을 지원하며, 선택한 ‘시설·입주’ 유형과는 다릅니다."
            ),
        )
    if (
        business_name == "실증·검증" and business.score and (equipment or scope.delivery)
        and not re.search(r"실증|검증지원|시험인증|테스트베드|성능시험지원", support)
    ):
        business = ScoreComponent(
            label="사업 유형", score=0, maximum=30,
            description="설비 구축은 별도의 실증·검증 지원 사업에 해당하지 않습니다.",
        )
    if role not in {_SUPPLIER, _ADOPTER}:
        return business, goal
    if evidence.equipment and not business.score:
        business.description = "생산설비 구축·고도화는 현재 선택한 사업 유형에 포함되지 않습니다."
    if role == _SUPPLIER:
        if goal_name in {"생산성 향상", "비용 절감"} and (
            "도입기업" in goal.quote or evidence.equipment and "공급기업" not in goal.quote
        ):
            goal = ScoreComponent(
                label="기대 성과",
                score=0,
                maximum=70,
                description="설비 도입에 따른 생산성 향상과 비용 절감은 도입기업의 성과입니다.",
            )
        if (
            evidence.equipment
            and "실증 레퍼런스" in goals
            and evidence.validation
            and not other_party_benefit(role, evidence.validation)
            and (goal.score < 70 or goal_name == "실증 레퍼런스" and "실증" not in goal.quote)
        ):
            goal = ScoreComponent(
                label="기대 성과",
                score=30,
                maximum=70,
                quote=evidence.validation,
                description="공급기업으로 설비를 구축하고 현장에서 성능을 검증하면 "
                "향후 실증 실적으로 활용할 기회가 있습니다.",
            )
        elif scope.delivery and "실증 레퍼런스" in goals and goal.score < 70:
            goal = ScoreComponent(
                label="기대 성과",
                score=30,
                maximum=70,
                quote=scope.delivery,
                description="공급기업으로 시스템을 구축하면 현장 적용 실적을 남길 수 있습니다.",
            )
        elif goal_name in {"후속 계약 확대", "신규 고객 확보"} and goal.score == 70:
            goal = ScoreComponent(
                label="기대 성과",
                score=30,
                maximum=70,
                quote=goal.quote,
                description=f"공급기업의 ‘{goal_name}’ 기회가 있지만 계약은 보장되지 않습니다.",
            )
    elif goal_name in {"후속 계약 확대", "신규 고객 확보"} and (
        "공급기업" in goal.quote or evidence.equipment and "도입기업" not in goal.quote
    ):
        goal = ScoreComponent(
            label="기대 성과",
            score=0,
            maximum=70,
            description="설비 도입만으로 신규 고객이나 후속 계약을 확보할 근거는 부족합니다.",
        )
    return business, goal
