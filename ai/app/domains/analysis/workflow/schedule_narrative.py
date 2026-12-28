"""Correct timing claims in generated text without altering source quotations."""

import re

from app.domains.analysis.schemas.feasibility import FeasibilityEvidence
from app.domains.analysis.schemas.result import AnalysisDraft, Eligibility, OpportunityDimensionType
from app.domains.analysis.workflow.application_schedule import (
    ApplicationSchedule,
    current_intake_tense,
    present_schedule,
)
from app.domains.analysis.workflow.deadlines import has_calendar_date, without_unknown_start
from app.domains.analysis.workflow.notice_insights import sentences

_OTHER_STEP = re.compile(
    r"투자심사|KITIA|수정제출|이의신청|사전접수|지난회차|전년도|조기마감|예산소진|취소"
    r"|마감(?:후|뒤|이후)|지나면|종료된후|마감된후|마감된경우|종료된경우"
)
_CLOSED = re.compile(
    r"(?:접수|신청|모집|제출)(?:기간|기한|마감일)?(?:은|는|이|가|도)?(?:이미|현재|모두)?"
    r"(?:종료(?:되었|됐|된|되어|로|입니다|상태|$)|마감(?:되었|됐|된|되어|으로|상태|$)|지났|지나서|만료)"
    r"|(?:마감(?:일|시각)?|접수기한|신청기한)(?:이|은|도|가)?(?:이미)?"
    r"(?:지났(?!다면|을경우|더라도|는지)|지나(?!면|기|지|야|도|더라도|는|간경우))"
    r"|(?:접수|신청).{0,30}(?:마감|종료)되(?:므로|어|며).{0,16}(?:불가|할수없)"
    r"|마감지남|접수종료로|접수가끝났|(?:신청|접수).{0,28}(?:마감|종료)(?:됐|되었)"
)
_OPEN = re.compile(
    r"현재(?:는)?(?:신규)?(?:신청|접수)(?:이|가|을|를|은|는)?(?:가능|할수있|받고있|진행중|기간중|중)"
    r"|(?:신청|접수)(?:을|를|이|가|는|은)?(?:현재)?(?:받고있|진행중|기간중|중입)"
    r"|(?:접수|신청).{0,28}아직(?:마감|종료)되지않"
)
_FUTURE = re.compile(r"(?:접수|신청)(?:가|이|은|는)?(?:아직)?(?:시작전|시작되지않|개시전)")
_BLOCKER = re.compile(
    r"미충족|부적격|해당하지않|갖추지못|제외대상|참여제한|미보유|불일치|자격이없"
    r"|충족하지(?:못|않)|등록되지않|보유하지않|기준미달"
)
_DISCOURAGE = re.compile(
    r"^(?:이번회차의?)?(?:신청|제출|제안서).{0,24}(?:권하지않|권장하지않|필요하지않)"
)
_MIXED = re.compile(
    r"^(.*?(?:없|있|않|맞|됐|었))(?:고|으며|지만),?\s*(?:분석일\s*)?(?:현재\s*)?(?:신청|접수)(?:도|가|는)\s*(?:이미\s*)?(?:종료|마감)(?:되었|됐)습니다\.$"
)
_PREFIX = re.compile(
    r"^(?:공고는\s*)?(?:분석일\s*)?현재\s*(?:신규\s*)?(?:신청|접수)[을를이가은는]?\s*"
    r"(?:받고\s*있지만|가능하지만|종료되었지만|마감되었지만|진행\s*중이지만),?\s*"
)


def _wrong(text: str, schedule: ApplicationSchedule) -> bool:
    compact = re.sub(r"\s+", "", text)
    if _OTHER_STEP.search(compact):
        return False
    if schedule.status == "CLOSED":
        return bool(_OPEN.search(compact) or _FUTURE.search(compact))
    if _CLOSED.search(compact):
        return True
    if schedule.status != "OPEN" and _OPEN.search(compact):
        return True
    return schedule.status != "UPCOMING" and bool(_FUTURE.search(compact))


def _deduplicate_deadline(text: str, schedule: ApplicationSchedule) -> str:
    """Only drop a standalone restatement. Preserve other dates and conditions."""
    if not schedule.end or not schedule.closing:
        return text
    day = schedule.end
    clock = schedule.closing
    hour = rf"0?{clock.hour}" if clock.hour < 10 else str(clock.hour)
    minute = rf"0?{clock.minute}분" if clock.minute else r"(?:00?분)?"
    deadline = (
        rf"(?:신청|접수|제출)(?:마감일?|기한)(?:은|는|이|가)?"
        rf"{day.year}년0?{day.month}월0?{day.day}일{hour}(?:시{minute}|:{clock.minute:02d})(?!\d)"
    )
    if len(re.findall(deadline, re.sub(r"\s+", "", text))) < 2:
        return text
    only = re.compile(deadline + r"(?:까지)?(?:입니다|로정했습니다)\.")
    retained = []
    seen = False
    for paragraph in re.split(r"\n\s*\n", text):
        parts = []
        for sentence in sentences(paragraph):
            compact = re.sub(r"\s+", "", sentence)
            if seen and only.fullmatch(compact):
                continue
            if re.search(deadline, compact):
                seen = True
            parts.append(sentence)
        if parts:
            retained.append(" ".join(parts))
    return "\n\n".join(retained)


def _repair(text: str, schedule: ApplicationSchedule, limit: int) -> str:
    if not text:
        return text
    if schedule.start:
        text = without_unknown_start(text) or schedule.notice
    paragraphs = []
    inserted = False
    wrong_closure = False
    tense_changed = False
    for paragraph in re.split(r"\n\s*\n", text):
        parts = []
        for sentence in sentences(paragraph):
            compact = re.sub(r"\s+", "", sentence)
            if wrong_closure and _DISCOURAGE.search(compact):
                wrong_closure = False
                continue
            wrong_closure = False
            if not _wrong(sentence, schedule):
                corrected = current_intake_tense(sentence, schedule)
                tense_changed |= corrected != sentence
                parts.append(corrected)
                continue
            wrong_closure = bool(_CLOSED.search(compact))
            mixed = _MIXED.fullmatch(sentence)
            if mixed:
                parts.append(mixed[1] + "습니다.")
            if not inserted:
                parts.append(schedule.notice)
                inserted = True
            rest = _PREFIX.sub("", sentence)
            if rest != sentence and rest:
                parts.append(rest)
        if parts:
            paragraphs.append(" ".join(parts))
    if not inserted and not tense_changed:
        return _deduplicate_deadline(text, schedule)
    repaired = _deduplicate_deadline("\n\n".join(paragraphs), schedule)
    if len(repaired) > limit:
        repaired = repaired.replace(schedule.notice, "").strip()
    return repaired if len(repaired) >= 10 else schedule.notice


def reconcile_schedule(
    draft: AnalysisDraft, facts: FeasibilityEvidence | None, schedule: ApplicationSchedule
) -> None:
    summary = draft.comparison_summary
    # A conflict must remain explicitly unresolved after reload. Without any
    # date evidence, keep the optional field empty for legacy comparison data.
    summary.application_schedule = (
        schedule if schedule.end or has_calendar_date(summary.application_deadline) else None
    )
    summary.application_deadline = present_schedule(summary.application_deadline, schedule)
    if schedule.status == "UNKNOWN":
        return
    if schedule.status == "CLOSED":
        # Current action advice still goes through the dedicated past-tense validator.
        draft.reason = _repair(draft.reason, schedule, 1000)
        summary.eligibility = _repair(summary.eligibility, schedule, 1000)
        return
    # The proposal recommendation is derived from eligibility. Its generic refusal
    # can reveal an erroneous closure but cannot independently establish a blocker.
    explanation = " ".join([draft.reason, draft.summary])
    time_rejection = any(
        _wrong(part, schedule) and _CLOSED.search(re.sub(r"\s+", "", part))
        for part in sentences(explanation + " " + (draft.proposal.draft_reason or ""))
    )
    if facts:
        for check in (facts.eligibility, facts.prerequisites):
            compact = re.sub(r"\s+", "", check.evidence)
            if (
                _wrong(check.evidence, schedule)
                and _CLOSED.search(compact)
                and not _BLOCKER.search(compact)
            ):
                time_rejection = True
                check.status = "UNKNOWN"
                check.evidence = "신청 기간 외의 필수 요건은 별도 확인이 필요합니다."
        # Missing company information does not independently prove a disqualification.
        if (
            time_rejection
            and facts.eligibility.status == "UNMET"
            and re.search(r"확인되지\s*않|확인할\s*수\s*없|미확인", facts.eligibility.evidence)
            and not _BLOCKER.search(re.sub(r"\s+", "", facts.eligibility.evidence))
        ):
            facts.eligibility.status = "UNKNOWN"
    if (
        time_rejection
        and draft.eligibility == Eligibility.INELIGIBLE
        and not _BLOCKER.search(re.sub(r"\s+", "", explanation))
        and (
            not facts
            or "UNMET"
            not in (
                facts.eligibility.status,
                facts.prerequisites.status,
                facts.prerequisites.partner,
            )
        )
    ):
        draft.eligibility = Eligibility.REVIEW_REQUIRED
    draft.summary = _repair(draft.summary, schedule, 4000)
    draft.reason = _repair(draft.reason, schedule, 1000)
    draft.key_points = list(dict.fromkeys(_repair(p, schedule, 1000) for p in draft.key_points))
    summary.eligibility = _repair(summary.eligibility, schedule, 1000)
    for section in draft.proposal.sections:
        section.body = _repair(section.body, schedule, 1000)
    draft.proposal.draft_reason = _repair(draft.proposal.draft_reason, schedule, 1000)
    for dimension in draft.opportunity.dimensions:
        if dimension.type != OpportunityDimensionType.URGENCY:
            dimension.reason = _repair(dimension.reason, schedule, 500)
