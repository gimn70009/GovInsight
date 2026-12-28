"""Select and check proposal evidence without changing application or scoring data."""
import re
from dataclasses import dataclass

from pydantic import Field

from app.core.schemas import CamelCaseModel
from app.domains.analysis.context.company_profile import CompanyProfile
from app.domains.analysis.proposals.plan_output import complete_sentences
from app.domains.analysis.schemas.request import AnalysisDocumentRequest
from app.domains.analysis.schemas.result import (
    StopCriterionType,
    StrategyDecision,
    StrategyStopCriterion,
)


class ProjectChoice(CamelCaseModel):
    selected: int
    alternative: int
    reason: str = Field(max_length=160)


class ProposedStop(StrategyStopCriterion):
    source_quote: str | None = Field(default=None, max_length=180)


def _compact(value: str) -> str:
    return re.sub(r"\s+", "", value).casefold()


# RFP tables often lose spaces and line breaks during document extraction.
_PROJECT = re.compile(
    r"(?:세부\s*)?과\s*제\s*명\s*[:：|]?\s*(.{5,180}?)"
    r"(?=\s*(?:연구\s*개발\s*단계|추진\s*방식|공모\s*방식|주관\s*연구개발기관"
    r"|지원\s*규모|개발\s*목표|사업\s*목적|과제\s*개요))", re.S,
)
_ROLES = re.compile(
    r"주관(?:연구개발)?기관유형(제한없음|기업|중소기업|대학|연구기관)"
    r"필수참여기관유형(제한없음|기업|중소기업|대학|연구기관)"
    r"(?=기후|기술분류|추진목적|총연구기간|연구기간|사업기간|지원규모|$)"
)
_OBLIGATION = re.compile(
    r"필수|의무|해야|하여야|불가|할수없|제외|미지원|한함|한정|이상|이하|미만|초과"
    r"|신청자격|지원대상|지원자격|참여제한|전과정수행|탈락|협약해약|이어야|여야|대상은"
)


@dataclass(frozen=True)
class Project:
    title: str
    header: str
    roles: tuple[str, str] | None
    scope: str = ""


def _projects(text: str) -> list[Project]:
    items = []
    matches = list(_PROJECT.finditer(text))
    for i, match in enumerate(matches):
        title = " ".join(match[1].split()).strip(" |")
        if re.search(
            r"과제명|작성요령|기재예시|\[/표\]|^(?:전체)?연구개발기간"
            r"|^(?:주관|공동|위탁)(?:연구개발)?기관(?:명|대표자|장)?$|^국문(?:영문)?$",
            _compact(title),
        ):
            continue
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = text[match.end():min(end, match.end() + 4000)]
        header = " ".join(body[:190].split())
        header = re.split(r"과\s*제\s*명", header)[0]
        roles = _ROLES.search(_compact(header))
        items.append(Project(title, header, (roles[1], roles[2]) if roles else None, body))
    return items


def _rank(project: Project, industries: list[str], skills: list[str]) -> tuple[int, int, int]:
    name = _compact(project.title)
    industry = any(term in name for term in industries)
    scope = _compact(project.scope)
    matches = sum(3 if term in name else int(term in scope) for term in skills)
    return (int(industry), matches, int(project.roles is not None))


def _notice_rules(text: str) -> dict[str, str]:
    """Only restore standalone unconditional exclusions, not examples or exceptions."""
    rules = {}
    lines = text.splitlines()
    for pos, raw in enumerate(lines):
        line = raw.strip(" *※◦○•▪-․\t").rstrip(".")
        if not 12 <= len(line) <= 150:
            continue
        if re.search(r"단,|다만|예시|제외하|예외|일부|특례|경우에만", line):
            continue
        if pos + 1 < len(lines) and re.match(r"[\s※*]*(?:단,|다만|예외)", lines[pos + 1]):
            continue
        value = _compact(line)
        if re.fullmatch(
            r"(?:민간|자기|기업|기관)부담금이(?:정부지원금|국비)보다"
            r"(?:낮|적)을경우,?(?:본사업은)?신청(?:할수없음|불가)", value,
        ):
            rules["funding"] = " ".join(line.split())
        if re.fullmatch(
            r"단순[^.]{1,70}(?:구입|구매|교체)(?:는|은|만은)지원대상에서제외", value,
        ):
            rules["purchase"] = " ".join(line.split())
    return rules


@dataclass(frozen=True)
class StrategyEvidence:
    projects: list[Project]
    exclusions: dict[str, str]
    sources: list[str]
    skills: tuple[str, ...] = ()

    def prompt(self) -> str:
        rows = []
        for i, p in enumerate(self.projects, 1):
            row = f"{i}. {p.title} | {p.header}"
            # Supply a short excerpt of the actual task, not a guessed fit label.
            for term in self.skills:
                match = re.search(r"\s*".join(map(re.escape, term)), p.scope, re.I)
                if match:
                    start, end = max(0, match.start() - 45), match.end() + 70
                    row += " | …" + " ".join(p.scope[start:end].split()) + "…"
                    break
            rows.append(row)
        if self.exclusions:
            rows.append("공고 명시 제외 조건\n" + "\n".join(self.exclusions.values()))
        return "\n".join(rows)


def strategy_evidence(
    document: AnalysisDocumentRequest, profile: CompanyProfile,
) -> StrategyEvidence:
    settings = document.evaluation_settings
    criteria = settings.data.criteria if settings else None
    industries = [_compact(x) for x in (
        criteria.industries if criteria else profile.target_industries
    ) if x.strip()]
    skills = {_compact(x) for x in (
        *profile.technologies, *(criteria.tasks if criteria else []),
    ) if x.strip()}
    # A compound setting may occur as separate words in the task specification.
    skills = sorted(skills | {
        word for label in skills for word in re.findall(r"[a-z]{2,}", label)
    }, key=lambda term: (-len(term), term))
    documents = [("", document.content_text or "")]
    documents.extend((a.file_name, a.extracted_text) for a in document.attachments
                     if a.extracted_text)
    projects = {}
    rules: dict[str, set[str]] = {}
    sources = []
    for name, text in documents:
        template = re.search(r"양식|서식|예시|참고자료", name)
        if not name.lower().endswith(".zip") and template:
            continue
        sources.append(_compact(text))
        for item in _projects(text):
            key = _compact(item.title)
            if key not in projects or (not projects[key].roles and item.roles):
                projects[key] = item
        if template:
            continue
        for key, line in _notice_rules(text).items():
            rules.setdefault(key, set()).add(line)
    ranked = sorted(projects.values(), key=lambda p: _rank(p, industries, skills), reverse=True)
    # Include one different field for comparison even when one industry dominates.
    candidates = ranked[:4]
    if len(ranked) > 4 and all(_rank(p, industries, skills)[0] for p in candidates):
        other = next((p for p in ranked[4:] if not _rank(p, industries, skills)[0]), None)
        if other:
            candidates[-1] = other
    # Include one relevant integrated track with potential subproject roles.
    if not any("통합형" in _compact(p.header) for p in candidates):
        integrated = next((
            p for p in ranked[4:] if "통합형" in _compact(p.header)
            and "세부" in p.title and _rank(p, industries, skills)[1]
        ), None)
        if integrated:
            candidates.append(integrated)
    exclusions = {}
    if len(projects) <= 1:
        for key, lines in rules.items():
            if len({_compact(line) for line in lines}) == 1:
                exclusions[key] = sorted(lines)[0]
    return StrategyEvidence(
        candidates, exclusions, sources, tuple(skills),
    )


def _overlap(left: str, right: str, size: int = 4) -> bool:
    left, right = _compact(left), _compact(right)
    return any(left[i:i + size] in right for i in range(len(left) - size + 1))


_ROLE_TYPE = r"(?:주관|필수\s*참여)\s*(?:연구개발)?기관(?:의)?\s*유형(?:\s*제한\s*여부)?"


def _remove_type_check(value: str) -> str:
    # Preserve other work in compound requests such as '주관기관 유형과 수행역량'.
    value = re.sub(_ROLE_TYPE + r"(?:과|,)\s*(?=[^.]{1,60}확인)", "", value)
    return re.sub(
        _ROLE_TYPE + r"을\s*(?:다시\s*)?확인합니다[.]?",
        "참여 예정 기관의 실제 역할과 투입 인력을 확인합니다.", value,
    )


def _project_context(strategy: dict, evidence: StrategyEvidence) -> None:
    choice = strategy.pop("project_choice", None)
    projects = evidence.projects
    if not projects or strategy["decision"] == StrategyDecision.NO_GO:
        return
    comparison = ""
    if len(projects) == 1:
        project = projects[0]
    elif (choice and 1 <= choice["selected"] <= len(projects)
          and 1 <= choice["alternative"] <= len(projects)
          and choice["selected"] != choice["alternative"]):
        project = projects[choice["selected"] - 1]
        other = projects[choice["alternative"] - 1]
        reason = complete_sentences(choice["reason"], limit=160) or ""
        if _overlap(project.title, reason, 3) and _overlap(other.title, reason, 3):
            comparison = reason
    else:
        return
    name = _compact(strategy["recommended_project"])
    # Require a distinctive piece of the selected title. Shared industry labels
    # alone cannot identify which of several related tracks a proposal targets.
    title = _compact(project.title)
    others = [_compact(p.title) for p in projects if p != project]
    fragments = (title[i:i + 4] for i in range(len(title) - 3))
    if not any(
        part in name and not any(part in other for other in others)
        for part in fragments
    ):
        return
    if project.roles:
        lead, partner = project.roles
        if lead == partner == "제한없음":
            facts = "이 과제는 주관기관과 필수 참여기관의 유형에 제한이 없습니다."
        else:
            facts = (f"주관기관 유형은 ‘{lead}’, 필수 참여기관 유형은 ‘{partner}’입니다."
                     .replace("제한없음", "제한 없음"))
        if "통합형" in _compact(project.header):
            facts = "통합형 과제입니다. " + facts
        participation = _remove_type_check(strategy["recommended_participation"])
        if not (lead == partner == "제한없음" and "유형에 제한이 없습니다" in participation):
            strategy["recommended_participation"] = complete_sentences(
                facts, participation, limit=500,
            )
        else:
            strategy["recommended_participation"] = participation
        for action in (strategy.get("plan") or {}).get("actions", []):
            action["detail"] = _remove_type_check(action["detail"])
    if comparison:
        strategy["decision_reason"] = complete_sentences(
            strategy["decision_reason"], comparison, limit=500,
        ) or strategy["decision_reason"]


def _verified_requirement(item: dict, sources: list[str]) -> bool:
    quote = _compact(item.get("source_quote") or "")
    condition = _compact(item["condition"])
    if not quote:
        quote = condition.rstrip(".")
    if len(quote) < 8 or not _OBLIGATION.search(quote):
        return False
    if re.search(r"제외하지않|필수아님|필수가아|제한없음|불필요|예시", quote):
        return False
    # A matching boilerplate ending alone cannot substantiate an unrelated claim.
    topic = re.sub(
        r"지원대상|신청자격|하여야|할수없|불가|합니다|습니다|입니다|신청을중단|필수|의무|[^가-힣a-z0-9]",
        " ", quote,
    )
    if not any(_overlap(term, condition, 3) for term in topic.split()):
        return False
    numbers = r"\d+(?:\.\d+)?(?:%|원|개사|개월|년|단계)?"
    if not set(re.findall(numbers, condition)) <= set(re.findall(numbers, quote)):
        return False
    return any(quote in source for source in sources)


def _stop_rules(strategy: dict, evidence: StrategyEvidence) -> None:
    official, internal = [], []
    for key, line in evidence.exclusions.items():
        if key == "funding":
            condition = re.sub(r"신청(?:할\s*수\s*없음|불가)$", "신청할 수 없습니다.", line)
            rationale = "신청 전 사업비 분담표에서 두 금액을 대조합니다."
        else:
            condition = line + "됩니다."
            rationale = "견적서와 사양서에서 단순 구입·교체에 해당하는 범위를 구분합니다."
        official.append(dict(
            type=StopCriterionType.OFFICIAL_REQUIREMENT,
            condition=condition, rationale=rationale,
        ))
    for item in strategy["stop_criteria"]:
        text = _compact(item["condition"])
        if ("purchase" in evidence.exclusions and "단순" in text
                and re.search("구입|구매|교체", text)):
            continue
        if "funding" in evidence.exclusions and re.search(r"부담금.{0,8}(정부지원금|국비)", text):
            continue
        verified = _verified_requirement(item, evidence.sources)
        item.pop("source_quote", None)
        if verified and item["type"] == StopCriterionType.OFFICIAL_REQUIREMENT:
            official.append(item)
        elif item["type"] == StopCriterionType.INTERNAL_RECOMMENDATION:
            internal.append(item)
    strategy["stop_criteria"] = (official + internal)[:4] or [dict(
        type=StopCriterionType.INTERNAL_RECOMMENDATION,
        condition="신청을 중단하기 전에 해당 공고의 필수조건과 예외를 원문에서 대조합니다.",
        rationale="중단 여부를 판단할 직접적인 원문 근거가 부족합니다.",
    )]


def verify_strategy(strategy: dict, evidence: StrategyEvidence) -> None:
    _project_context(strategy, evidence)
    _stop_rules(strategy, evidence)
