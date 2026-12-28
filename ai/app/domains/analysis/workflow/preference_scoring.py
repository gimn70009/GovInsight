"""Compute preference scores from current notice excerpts and saved selections."""

import re
import unicodedata
from dataclasses import replace

from app.domains.analysis.schemas.feasibility import (
    ConfiguredOpportunityAssessment,
    PreferenceMatch,
    WorkMatch,
)
from app.domains.analysis.schemas.request import AnalysisDocumentRequest
from app.domains.analysis.schemas.result import OpportunityDimension, ScoreComponent
from app.domains.analysis.workflow.industry_scope import has_sector_evidence
from app.domains.analysis.workflow.preference_evidence import (
    Hit,
    PreferenceEvidence,
    compact,
    is_survey_qualification,
    search_preferences,
)
from app.domains.analysis.workflow.role_scoring import (
    applicant_task,
    generic_training,
    matched_role,
    other_party_benefit,
    role_value,
)
from app.domains.analysis.workflow.workforce_support import (
    EMPLOYER_BENEFIT,
    HIRING,
    OPERATING_COST,
    TRAINING,
    third_party_training,
)

_TARGET = re.compile(
    r"(?:지원|모집|대상|적용|사업|공모|신청)\s*(?:대상\s*)?(?:산업|분야|업종)"
    r"|(?:지원|모집|신청)\s*대상|(?:산업|분야|업종|기업)(?:을|를|에|에\s*대한)?\s*(?:지원|모집)"
    r"|(?:산업|분야|업종|기업)(?:을|를)\s*대상|(?:참여|신청)\s*가능\s*(?:산업|업종|분야|기업)"
)
# Only explicitly labelled lists are eligible for recovery without a model quote.
_LIST = re.compile(
    r"(?:지원|모집|대상|적용|공모)\s*(?:대상\s*)?(?:산업|분야|업종)"
    r"\s*(?:[:：)）〉】]|는|은|이란)\s*[^□■○●※\n;。.!?:：]{2,144}"
)
_NEGATIVE = re.compile(r"제외|지원\s*(?:불가|제한|금지)|대상이?\s*아[닌니]|신청\s*불가|미지원")
_CONTEXT = re.compile(
    r"예시|예를\s*들|예\s*[:)]|동향|선정\s*사례|추진\s*배경|기존\s*실적|전년도|과거\s*사례"
)
_BAD_PREFIX = re.compile(
    r"(?:제외|불가|제한|예시|전년도|과거|기존|예\s*[:)])\s*(?:분야|업종|산업|대상)?\s*[:)]?\s*$"
)
_BAD_SUFFIX = re.compile(
    r"\s*(?:분야|업종|산업|기업|\))?\s*(?:은|는|을|를)?\s*"
    r"(?:지원\s*)?(?:제외|불가|미지원|대상이?\s*아[닌니])"
)
_BOUNDARY = re.compile(r"[□■○●※\n;。!?]|\.\s")
_TABLE_HEADER = re.compile(
    r"(?:지원|모집|대상)\s*(?:대상\s*)?(?:산업\s*분야|산업|분야|업종)"
    r"[^□■.!?]{0,100}?\[표\]"
)


def _normalize(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).split())


def _verified(quote: str, sources: list[str]) -> str:
    excerpt = _normalize(quote)
    if len(re.sub(r"\s", "", excerpt)) < 4 or _NEGATIVE.search(excerpt):
        return ""
    for source in sources:
        start = source.find(excerpt)
        while start >= 0:
            # Check for an omitted negation immediately outside a quoted fragment.
            before = _BOUNDARY.split(source[max(0, start - 20) : start])[-1]
            end = start + len(excerpt)
            after = _BOUNDARY.split(source[end : end + 18])[0]
            if not (_BAD_PREFIX.search(before) or _BAD_SUFFIX.match(after)):
                return excerpt
            start = source.find(excerpt, start + 1)
    return ""


def _industry_names(choices: list[str], quote: str) -> list[str]:
    compact = re.sub(r"\s+", "", quote)
    names = []
    for name in dict.fromkeys(choices):
        # The catalog uses middle dots for combined categories such as 자동차·부품.
        term = re.escape(_normalize(name).replace(" ", "")).replace("·", r"[·,/ㆍ]?")
        if name == "조선":
            term += r"(?!시대|왕조|일보|왕실|족)"
        if term and re.search(term, compact):
            names.append(name)
    return names


def _table_target(source: str, choices: list[str]) -> ScoreComponent | None:
    """Read a labelled support table without treating background text as target industries."""
    for header in _TABLE_HEADER.finditer(source):
        if _CONTEXT.search(header.group()) or _NEGATIVE.search(header.group()):
            continue
        if _BAD_PREFIX.search(source[max(0, header.start() - 20) : header.start()]):
            continue
        end = source.find("[/표]", header.end(), header.end() + 6000)
        if end < 0:
            continue
        for line in source[header.end() : end].splitlines():
            row = _normalize(line)
            if not row or _NEGATIVE.search(row) or _CONTEXT.search(row):
                continue
            names = _industry_names(choices, row)
            if not names:
                continue
            cells = [_normalize(c) for c in line.split("\t")]
            if (
                len(cells) >= 2
                and re.fullmatch(r"[가-힣]{2,6}(?:권|도|시)", cells[0])
                and len(cells[1]) <= 50
                and any(name in cells[1] for name in names)
            ):
                description = (
                    f"{cells[0]}의 ‘{cells[1]}’ 분야는 우리 회사의 관심 산업과 일치합니다."
                )
            else:
                description = f"지원 대상에 관심 산업인 {', '.join(names)} 분야가 포함됩니다."
            if len(row) > 200:
                pos = next((row.find(n) for n in names if n in row), -1)
                if pos < 0:
                    continue
                start = max(0, pos - 40)
                row = row[start : start + 160]
            return ScoreComponent(
                label="관심 산업",
                score=40,
                maximum=40,
                quote=row,
                description=description,
            )
    return None


def _industry(
    match: PreferenceMatch, choices: list[str], sources: list[str], raw_sources: list[str]
) -> ScoreComponent:
    quote = _verified(match.quote, sources)
    candidates = [quote] if quote and match.status != "NONE" else []
    for source in raw_sources:
        for found in _LIST.finditer(source):
            text = _normalize(found.group())
            if len(text) > 200:
                continue
            if _industry_names(choices, text) and _verified(text, sources):
                candidates.append(text)
    best, target = [], ""
    for text in candidates:
        if _CONTEXT.search(text) or not _TARGET.search(text) or "□" in text:
            continue
        names = _industry_names(choices, text)
        if len(names) > len(best):
            best, target = names, text
    if best:
        names = ", ".join(best)
        return ScoreComponent(
            label="관심 산업",
            score=40,
            maximum=40,
            quote=target,
            description=f"공고의 지원 대상에 관심 산업인 {names} 분야가 포함됩니다.",
        )
    for source in raw_sources:
        target_row = _table_target(source, choices)
        if target_row:
            return target_row
    if (
        match.status == "RELATED"
        and match.selected in choices
        and quote
        and not _CONTEXT.search(quote)
        and _TARGET.search(quote)
        and has_sector_evidence(quote)
    ):
        return ScoreComponent(
            label="관심 산업",
            score=15,
            maximum=40,
            quote=quote,
            description=f"공고의 지원 분야는 관심 산업 ‘{match.selected}’에 인접합니다.",
        )
    return ScoreComponent(
        label="관심 산업",
        score=0,
        maximum=40,
        description="공고에 명시된 지원 분야와 관심 산업 사이에 직접적인 접점은 드러나지 않습니다.",
    )


def _match(
    match: WorkMatch,
    choices: list[str],
    sources: list[str],
    label: str,
    maximum: int,
    related: int,
    direct_text: str,
    related_text: str,
    missing_text: str,
) -> ScoreComponent:
    quote = _verified(match.quote, sources)
    selected = match.selected.strip()
    score, text = 0, missing_text
    if match.status == "UNKNOWN":
        score, text = related, related_text
    elif selected in choices and quote and not _CONTEXT.search(quote):
        if match.status == "DIRECT":
            score, text = maximum, direct_text
        elif match.status == "RELATED":
            score, text = related, related_text
    focus = _normalize(match.focus)
    detail = f" ‘{focus}’" if len(focus) >= 2 and focus in quote and focus != selected else ""
    if score == maximum and detail:
        if label == "사업 유형":
            text = "이 사업은{1} 항목을 포함해 우리 회사가 선호하는 ‘{0}’ 유형에 해당합니다."
        elif label == "기대 성과":
            text = (
                "특히{1} 기회를 활용하면 ‘{0}’ 확보에 도움이 됩니다."
                if selected.endswith("레퍼런스")
                else "특히{1} 항목은 우리 회사의 ‘{0}’ 목표와 직접 연결됩니다."
            )
    return ScoreComponent(
        label=label,
        score=score,
        maximum=maximum,
        quote=quote if score and match.status != "UNKNOWN" else "",
        description=text.format(selected, detail),
    )


def _dimension(kind: str, items: list[ScoreComponent], cap: int, reason: str) -> dict:
    total = sum(item.score for item in items)
    return OpportunityDimension(
        type=kind,
        score=min(total, cap),
        reason=reason,
        breakdown=items,
    ).model_dump()


def _scoped_technology(hit: Hit, evidence: PreferenceEvidence) -> ScoreComponent:
    topics = [hit.selected] + [
        h.selected
        for h in evidence.hits["task"].values()
        if h.direct and h.quote == hit.quote and h.selected != hit.selected
    ][:2]
    names = ", ".join(topics)
    action = re.search(
        re.escape(hit.selected).replace(r"\ ", r"\s*")
        + r"(?:장치|시스템|설비)?\s*(?:추가\s*)?(?:설치|도입|개발|구축|고도화)",
        hit.quote,
    )
    if action and "지원" in hit.quote:
        description = (
            f"지원 내용 중 ‘{action[0]}’ 항목이 관심 과업인 ‘{hit.selected}’에 해당합니다."
        )
    elif hit.subject and hit.subject not in topics:
        description = f"‘{hit.subject}’ 분야의 기술 범위에 {names} 항목이 포함됩니다."
    else:
        area = {
            "기업 육성": "기업을 모집하는 기술 분야",
            "교육·행사": "교육·행사 주제",
            "연구개발": "연구개발 대상",
            "수요조사": "수요조사 대상",
            "실증": "실증 대상",
            "용역·입찰": "수행 과업",
        }.get(evidence.kind, "수행 범위")
        description = f"{area}에 우리 회사가 선택한 ‘{names}’ 항목이 포함됩니다."
    return ScoreComponent(
        label="기술·과업",
        score=40,
        maximum=40,
        quote=hit.quote,
        description=description,
    )


def _role_component(
    facts: ConfiguredOpportunityAssessment,
    choices: list[str],
    evidence: PreferenceEvidence,
) -> ScoreComponent:
    model = facts.role
    found = evidence.hits.get("role", {})
    selected = model.selected.strip()
    role = matched_role(facts, choices, evidence)
    if evidence.applicant.operator:
        return ScoreComponent(
            label="참여 역할",
            score=0,
            maximum=20,
            description=f"이번 공고는 사업을 운영할 {evidence.applicant.operator}을 모집합니다.",
        )
    if role:
        descriptions = {
            "컨소시엄 참여기업": "희망한 대로 컨소시엄을 구성해 신청할 수 있습니다.",
            "지원사업 수혜기업": "선정 기업이 지원을 받으므로 희망한 수혜기업 역할과도 맞습니다.",
            "기술 수요조사 제안기업": "필요한 기술을 제안하는 수요조사여서 희망 역할과도 맞습니다.",
            "사업화 추진기업": "희망한 대로 사업화를 직접 추진할 기업을 모집합니다.",
        }
        if role == "기술·서비스 공급기업" and evidence.applicant.registry:
            descriptions[role] = (
                "희망한 공급기업 역할로 참여하려면 공고에서 지정한 공급기업 명부에 등록해야 합니다."
            )
        return ScoreComponent(
            label="참여 역할",
            score=20,
            maximum=20,
            quote=(evidence.applicant.registry if role == "기술·서비스 공급기업" else "")
            or found[role].quote,
            description=descriptions.get(role, f"희망한 ‘{role}’ 역할도 모집합니다."),
        )
    if found:
        actual = next(iter(found))
        description = (
            "다만 이번 모집 대상인 ‘지원사업 수혜기업’은 희망 참여 역할에 포함되지 않습니다."
            if actual == "지원사업 수혜기업"
            else f"다만 모집하는 ‘{actual}’ 역할은 희망 참여 역할에 없습니다."
        )
        return ScoreComponent(
            label="참여 역할",
            score=0,
            maximum=20,
            quote=found[actual].quote,
            description=description,
        )
    if model.status in {"UNKNOWN", "DIRECT"} and (selected in choices or not selected):
        return ScoreComponent(
            label="참여 역할",
            score=5,
            maximum=20,
            description="다만 모집 안내만으로는 희망 역할을 맡을 수 있는지 분명하지 않습니다.",
        )
    return ScoreComponent(
        label="참여 역할",
        score=0,
        maximum=20,
        description="공고에 명시된 모집 역할과 희망 참여 방식이 일치하지 않습니다.",
    )


def _benefit_match(
    model: WorkMatch,
    hit: Hit | None,
    sources: list[str],
    evidence: PreferenceEvidence,
    choices: list[str],
    role: str,
) -> WorkMatch:
    if model.selected == HIRING or (
        model.selected == TRAINING and third_party_training(compact(model.quote))
    ):
        # Use the verified award row even when the model chose a staffing obligation.
        model = model.model_copy(update={"status": "NONE", "quote": ""})
    if model.selected == "전문 인력 확보" and (
        evidence.applicant.operator
        or re.search(r"배치|필수|의무|채용예정|확보해야", compact(model.quote))
        or not re.search(r"(?:전문|연구)(?:인력|인재)", compact(model.quote))
    ):
        model = model.model_copy(update={"status": "NONE", "quote": ""})
    if other_party_benefit(role, model.quote) or (
        evidence.applicant.operator
        and not evidence.applicant.benefits_operator(compact(model.quote))
    ):
        model = model.model_copy(update={"status": "NONE", "quote": ""})
    if hit is None:
        if evidence.is_example(model.quote) and model.status == "DIRECT":
            return model.model_copy(update={"status": "RELATED"})
        return model
    if (
        model.status == "DIRECT"
        and model.selected in choices
        and _verified(model.quote, sources)
        and not _CONTEXT.search(model.quote)
        and not evidence.is_example(model.quote)
        and (
            (
                hit.direct
                and model.selected == hit.selected
                and model.focus in model.quote
                and model.focus
            )
            or (not hit.direct and hit.context == "지원 예시")
        )
    ):
        return model
    return WorkMatch(
        selected=hit.selected,
        quote=hit.quote,
        status="DIRECT" if hit.direct else "RELATED",
        focus=hit.focus,
    )


def _workforce_fit(
    support: Hit,
    evidence: PreferenceEvidence,
    title: str,
    industry: ScoreComponent,
    role: ScoreComponent,
    business: ScoreComponent,
) -> dict | None:
    """Compare support purpose in place of industry and task, without stacking scores."""
    if support.context == OPERATING_COST:
        score = 20
        reason = (
            f"이번 공고는 {evidence.applicant.operator}을 모집합니다. "
            "우리 회사가 직접 사업을 운영하고 전담인력을 배치할 수 있는지가 중요합니다."
        )
        business.description = (
            "사업에 투입하는 전담인력의 인건비를 운영비로 쓸 수 있어 "
            "우리 회사가 선택한 ‘인력·채용’과 일부 맞습니다."
        )
    elif support.context == EMPLOYER_BENEFIT and evidence.workforce.primary(
        title, compact(support.quote), industry.score >= 30
    ):
        score = 80
        reason = (
            f"기업이 직접 받는 지원이 우리 회사가 선택한 ‘{support.selected}’ 유형에 해당합니다. "
            f"{role.description}"
        )
        if support.selected == HIRING:
            text = compact(support.quote)
            benefit = (
                "인건비 지원" if "인건비" in text or "임금" in text
                else "인재 매칭" if "매칭" in text or "알선" in text
                else "채용·고용 지원"
            )
        else:
            benefit = "재직자 교육·훈련비 지원"
        business.description = f"선정 기업은 {benefit}을 받을 수 있습니다."
    else:
        return None
    purpose = ScoreComponent(
        label="지원 목적", score=score, maximum=80, description=reason, quote=support.quote
    )
    return _dimension("COMPANY_FIT", [purpose, role], 100, reason)


def _applicable_matches(
    facts: ConfiguredOpportunityAssessment, evidence: PreferenceEvidence
) -> ConfiguredOpportunityAssessment:
    """Bind each semantic judgment to the actor and purpose of its own source excerpt."""
    notice = facts.notice
    rejected = set()
    if notice:
        if notice.task_scope not in {"WORK", "TOPIC"}:
            rejected.add("task")
        if notice.benefit_for != "APPLICANT" and not (
            notice.benefit_for == "OPERATOR" and evidence.applicant.operator
        ):
            rejected.add("business_type")
        if notice.outcome_for != "APPLICANT":
            rejected.add("goal")
    if evidence.kind == "수요조사" and is_survey_qualification(facts.task.quote):
        rejected.add("task")
    if not rejected:
        return facts
    empty = WorkMatch(selected="", quote="", focus="", status="NONE")
    return facts.model_copy(update={key: empty for key in rejected})


def _scope_hits(evidence: PreferenceEvidence, facts: ConfiguredOpportunityAssessment):
    """A keyword in a rejected excerpt is not independent corroboration."""
    accepted = _applicable_matches(facts, evidence)
    if accepted is facts:
        return evidence, facts
    groups = evidence.hits.copy()
    for key in ("task", "business_type", "goal"):
        original = getattr(facts, key)
        if original is getattr(accepted, key) or not original.quote:
            continue
        excerpt = compact(original.quote)
        if len(excerpt) < 4 or not _verified(
            original.quote, [_normalize(s) for s in evidence.sources]
        ):
            continue
        groups[key] = {
            name: hit for name, hit in groups.get(key, {}).items()
            if not (excerpt in compact(hit.quote) or compact(hit.quote) in excerpt)
        }
    return replace(evidence, hits=groups), accepted


def configured_dimensions(
    document: AnalysisDocumentRequest,
    facts: ConfiguredOpportunityAssessment,
    evidence: PreferenceEvidence | None = None,
) -> list[dict]:
    evidence = evidence or search_preferences(document)
    evidence, facts = _scope_hits(evidence, facts)
    criteria = document.evaluation_settings.data.criteria
    raw = evidence.sources
    sources = [_normalize(source) for source in raw if source]
    scope = evidence.industry_scope
    allowed = [name for name in criteria.industries if name not in scope.excluded]
    industry = _industry(facts.industry, allowed, sources, raw)
    selected_industry = evidence.best("industry")
    if selected_industry and industry.score < 40:
        name = selected_industry.selected
        industry = ScoreComponent(
            label="관심 산업",
            score=40,
            maximum=40,
            quote=selected_industry.quote,
            description=f"관심 산업인 {name} 분야가 세부 모집 대상에 포함됩니다.",
        )
    covered = scope.coverage(allowed) if industry.score < 30 else None
    if covered:
        group, members, proof = covered
        names = "·".join(members[:3]) + (" 등" if len(members) > 3 else "")
        target = "도입기업을 모집해" if "도입기업" in compact(proof) else "지원 대상을 정해"
        industry = ScoreComponent(
            label="관심 산업",
            score=30,
            maximum=40,
            quote=proof,
            description=(f"{group} 전반에서 {target} 관심 산업인 {names} 분야도 포함됩니다."),
        )
    elif not allowed:
        industry.description = "선택한 관심 산업은 이번 공고의 지원 대상에서 제외됩니다."
    elif not industry.score and not scope.groups and not any(_TARGET.search(s) for s in sources):
        industry.description = "지원 대상을 특정 산업으로 한정하는 조건은 명시돼 있지 않습니다."
    applicant = matched_role(facts, criteria.roles, evidence)
    task = _match(
        facts.task,
        criteria.tasks,
        sources,
        "기술·과업",
        40,
        20,
        "공고의{1} 수행 범위에는 우리 회사가 찾는 ‘{0}’ 과업이 포함됩니다.",
        "공고의{1} 업무는 우리 회사가 찾는 ‘{0}’ 과업과 일부 겹칩니다.",
        "다만 공고에서 요구하는 업무와 산출물은 관심 과업과 직접 연결되지 않습니다.",
    )
    selected_task = evidence.best("task", include_related=True)
    if applicant == "기술·서비스 공급기업" and evidence.applicant.external_consulting:
        selected_task = max(
            (
                h
                for h in evidence.hits.get("task", {}).values()
                if h.direct and ("컨설팅" not in h.quote or "공급기업" in h.quote)
            ),
            key=lambda h: h.rank,
            default=None,
        )
    if selected_task and selected_task.direct:
        task = _scoped_technology(selected_task, evidence)
    elif evidence.is_example(task.quote) or (
        selected_task and selected_task.context == "지원 예시" and not task.score
    ):
        name = facts.task.selected if task.score else selected_task.selected
        task = ScoreComponent(
            label="기술·과업",
            score=20,
            maximum=40,
            quote=task.quote if task.score else selected_task.quote,
            description=f"관심 과업인 ‘{name}’ 관련 내용은 지원 가능한 예시로 제시돼 있습니다.",
        )
    elif (
        task.score
        and evidence.kind == "용역·입찰"
        and re.search(r"배경|산업\s*동향|보유\s*현황|모집\s*분야", task.quote)
    ):
        task = ScoreComponent(
            label="기술·과업",
            score=0,
            maximum=40,
            description="해당 기술은 용역의 수행 업무나 납품 요건으로 제시되지 않았습니다.",
        )
    elif (
        task.score
        and facts.task.selected == "AI 에이전트"
        and ("에이전트" not in task.quote and "agent" not in task.quote.casefold())
    ):
        broad_ai = re.search(r"인공\s*지능|(?<![a-z])ai(?![a-z])", task.quote, re.I)
        task = ScoreComponent(
            label="기술·과업",
            score=20 if broad_ai else 0,
            maximum=40,
            quote=task.quote if broad_ai else "",
            description=(
                "인공지능 분야를 다루지만 AI 에이전트까지 명시하지는 않았습니다."
                if broad_ai
                else "관심 과업인 AI 에이전트와 직접 연결되는 업무가 없습니다."
            ),
        )
    had_task_match = task.score > 0
    unverified_course = (
        not (selected_task and selected_task.direct)
        and task.score > 0
        and generic_training(document.evaluation_settings, facts.task.selected, task.quote)
    )
    if unverified_course:
        task = ScoreComponent(
            label="기술·과업",
            score=0,
            maximum=40,
            description="교육 과정에 구체적인 기술 교육 주제가 명시되지 않았습니다.",
        )
    else:
        matched_task = (
            selected_task.selected
            if selected_task and selected_task.quote == task.quote
            else facts.task.selected
        )
        task = applicant_task(document.evaluation_settings, evidence, applicant, task, matched_task)
    role = _role_component(facts, criteria.roles, evidence)

    def best_benefit(key: str) -> Hit | None:
        return max(
            (
                h
                for h in evidence.hits.get(key, {}).values()
                if (h.direct or h.context) and not other_party_benefit(applicant, h.quote)
            ),
            key=lambda h: (h.direct, h.context in {EMPLOYER_BENEFIT, OPERATING_COST}, h.rank),
            default=None,
        )

    support = best_benefit("business_type")
    outcome = best_benefit("goal")
    if support and support.context == "연계 지원" and outcome and outcome.context == "연계 지원":
        # The annex may describe many separately awarded programs for different applicants.
        outcome = next(
            (
                h
                for h in evidence.hits["goal"].values()
                if h.context == "연계 지원" and h.quote == support.quote
            ),
            None,
        )
    business_match = _benefit_match(
        facts.business_type, support, sources, evidence, criteria.business_types, applicant
    )
    goal_match = _benefit_match(facts.goal, outcome, sources, evidence, criteria.goals, applicant)
    # Only the operator expense match may cite a verified budget row from a plan.
    business_sources = sources
    if support and support.context == OPERATING_COST and evidence.workforce.operating:
        business_sources = [*sources, _normalize(evidence.workforce.operating)]
    business = _match(
        business_match,
        criteria.business_types,
        business_sources,
        "사업 유형",
        30,
        15,
        "우리 회사가 선호하는 ‘{0}’ 유형의 사업입니다.",
        "이 사업의{1} 지원은 선호하는 ‘{0}’ 유형과 일부 겹칩니다.",
        "공고의 지원 방식은 우리 회사가 선호하는 사업 유형과 차이가 있습니다.",
    )
    goal = _match(
        goal_match,
        criteria.goals,
        sources,
        "기대 성과",
        70,
        30,
        "특히{1} 지원을 활용하면 ‘{0}’ 목표 달성에 도움이 됩니다.",
        "이 사업은{1} 지원을 통해 ‘{0}’ 목표 달성에 간접적으로 도움이 됩니다.",
        "지원 내용만으로는 우리 회사가 기대하는 성과까지 이어진다고 보기 어렵습니다.",
    )
    if support and support.context == "연계 지원" and business.score == 15:
        business.description = (
            f"선호하는 ‘{support.selected}’ 유형에 해당하는 ‘{support.focus or support.selected}’ "
            "지원은 연계 사업에 별도로 선정돼야 받을 수 있습니다."
        )
    if outcome and outcome.context and goal.score == 30 and outcome.focus:
        qualifier = {"지원 예시": "지원 예시에 포함된 ", "연계 지원": "연계 사업의 "}.get(
            outcome.context, ""
        )
        goal.description = (
            f"{qualifier}‘{outcome.focus}’ 기회를 활용하면 ‘{outcome.selected}’에 도움이 됩니다."
        )
    business, goal = role_value(
        applicant,
        evidence,
        criteria.goals,
        business,
        goal,
        business_match.selected,
        goal_match.selected,
    )
    workforce_fit = None
    if support and business.score and allowed and not facts.promotion_only:
        workforce_fit = _workforce_fit(
            support, evidence, compact(document.title), industry, role, business
        )
    fit_cap = 100 if task.score and allowed else 40 if industry.score or task.score else 20
    fit_reasons = [industry.description, task.description, role.description]
    if (
        selected_industry
        and selected_task
        and selected_task.direct
        and selected_task.subject
        and (
            selected_industry.heading == selected_task.heading
            and selected_industry.subject
            and selected_industry.subject != selected_task.subject
        )
    ):
        fit_reasons.insert(2, "두 분야의 신청 요건은 각각 따로 살펴봐야 합니다.")
    # Only cite an actual completed project with an explicit connection to a matched field.
    if (selected_industry or covered) and document.evaluation_settings.revision:
        fields = covered[1][:3] if covered else [selected_industry.selected]
        company = document.evaluation_settings.data.company
        project = next(
            (
                p
                for p in company.projects
                if p.status == "COMPLETED"
                and len(p.title) <= 65
                and any(compact(name) in compact(p.title) for name in fields)
            ),
            None,
        )
        if project:
            fit_reasons.insert(
                1, f"우리 회사의 ‘{project.title}’ 완료 실적도 해당 분야와 관련됩니다."
            )
    if not industry.score and not task.score:
        fit_reasons = [
            task.description
            if had_task_match
            else "지원 분야와 수행 내용이 우리 회사의 관심 조건과 겹치는 부분은 적습니다."
        ]
        if role.score != 5:
            fit_reasons.append(role.description)
    value_reason = " ".join([business.description, goal.description])
    if evidence.kind == "수요조사" and not industry.score and not task.score:
        fit_reasons = [
            "이번 조사 범위에서 우리 회사의 관심 산업이나 희망 과업과 "
            "직접 연결되는 내용은 찾지 못했습니다.",
            role.description,
        ]
    if evidence.kind == "수요조사" and not business.score and not goal.score:
        value_reason = (
            "이번 수요조사에 참여해도 후속 연구과제 선정이나 연구비 지원이 확정되지는 않습니다."
        )
    if facts.promotion_only:
        value_reason = "행사 참여와 홍보·교류가 중심이므로 후속 계약이나 매출을 보장하지 않습니다."
    if evidence.kind == "선정 결과":
        role.score = 0
        role.description = "이번 안내에서는 신규 참여기관을 모집하지 않습니다."
        fit_reasons = ["선정 결과 안내로, 신규 과업을 수행할 기업을 모집하는 단계가 아닙니다."]
        value_reason = "기존 신청 건의 결과와 후속 절차를 확인하는 안내입니다."
    fit = _dimension("COMPANY_FIT", [industry, task, role], fit_cap, " ".join(fit_reasons))
    if workforce_fit and workforce_fit["score"] > fit["score"]:
        fit = workforce_fit
    return [
        fit,
        _dimension(
            "BUSINESS_VALUE",
            [business, goal],
            40 if facts.promotion_only else 100,
            value_reason,
        ),
        {
            "type": "FEASIBILITY",
            "score": 0,
            "reason": "확인한 항목별 근거로 실행 가능성을 산정합니다.",
        },
        {"type": "URGENCY", **facts.urgency.model_dump()},
    ]
