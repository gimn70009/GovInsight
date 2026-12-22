"""Conservative calendar-date selection for application closure decisions."""

import re
from datetime import date

_DATE = re.compile(
    r"(?<!\d)(20\d{2})\s*(?:[-./]|년)\s*(\d{1,2})\s*(?:[-./]|월)\s*"
    r"(\d{1,2})(?!\d)(?:\s*일|\.)?"
)
_PARTIAL_DATE = re.compile(
    r"(?<!\d)(?:\d{1,2}\s*월\s*\d{1,2}\s*일|\d{1,2}[-./]\d{1,2})(?![\d%])"
)
_RANGE = re.compile(r"[~∼～–—-]|부터|\bto\b", re.IGNORECASE)
# Hyphens inside words (e.g. a submission portal) do not open a date range.
_WORD_DASH = re.compile(r"(?<=[^\W\d_])[-–—](?=[^\W\d_])")
_DATE_SUFFIX = re.compile(
    r"(?:\s*\([^()\n]*\))?"
    r"(?:[T\s]+(?:오전|오후)?\s*\d{1,2}(?::\d{2}|시(?:\s*\d{1,2}\s*분)?))?\s*"
)
_DEADLINE_LABEL = re.compile(
    r"(?:(?:신청(?:서)?|접수|제출)\s*"
    r"(?:마감(?:일시?|시각)?|종료일|기한|기간)|마감(?:일시?|시각))"
    r"\s*(?:[은는이가]\s*)?[:：]?\s*(?=[~∼～]?\s*20\d{2})"
)
_OTHER_DATE_ROLE = re.compile(
    r"(?:분석|공고|게시|작성|기준|발표|평가|심사|행사)(?:일시?|날짜|기간|시각)"
    r"|(?:분석|공고|게시|작성|발표|평가|심사|행사)\s*기준"
    r"|(?:사업|신청|접수|제출)\s*(?:시작|종료|개시)(?:일시?|날짜|시각)?"
    r"|사업\s*기간"
)
_NON_APPLICATION_LABEL = re.compile(r"(?:평가|발표|심사|행사|공고|게시|작성|사업)\s*$")
_OPEN_END = re.compile(r"시작|개시|이후|미정|미확정|상시|예산\s*소진|별도\s*공지")
_UNKNOWN_START = re.compile(
    r"(?:^|(?<=다\.)|(?<=\n))\s*(?:정확한\s*)?(?:신청|접수|제출)(?:\s*접수)?\s*"
    r"(?:기간의?\s*)?(?:시작|개시)\s*(?:일자|일)?[은는이가]?\s*(?:원문에서(?:는)?\s*)?"
    r"(?:확인(?:할\s*수\s*없|하지\s*못했|되지\s*않았)습니다|"
    r"명시되지\s*않았습니다|불분명합니다|(?:미확인|미상|미정)(?:입니다)?)\.?(?=\s|$)"
)


def without_unknown_start(text: str) -> str:
    """A missing opening date says nothing about an independently stated deadline."""
    return _UNKNOWN_START.sub("", text).strip()


_EARLY_CLOSE = re.compile(
    r"예산\s*소진\s*(?:시|될\s*경우|되는\s*경우|하면)\s*"
    r"(?:(?:신청|접수|신청[·‧/]접수)(?:가|는|를)?\s*)?"
    r"(?:조기\s*)?(?:마감|종료)(?:될\s*수\s*있|할\s*수\s*있|됩니다|합니다|가능|(?=[\s.)]|$))"
)


def has_early_closure_warning(text: str) -> bool:
    return bool(_EARLY_CLOSE.search(text))


def _fixed_schedule(text: str) -> str:
    """Remove a prospective warning only when a separate closing date is explicit."""
    if not has_early_closure_warning(text):
        return text
    schedule = _EARLY_CLOSE.sub("", text)
    if not re.search(r"까지|마감|기한", schedule) or re.search(
        r"취소|마감되었|마감됐|종료되었|종료됐|예산\s*소진", schedule
    ):
        return text
    return schedule

# Only unconditional, single-date deadline fields are made time-neutral. Early
# closure, cancellations, changed schedules and multiple dates must stay intact.
_FIXED_DEADLINE = re.compile(
    r"^(?P<schedule>(?:(?:신청|접수|제출)[ \t]*(?:마감(?:일시?|시각)?|기한)?[ \t]*[:：]?[ \t]*)?"
    r"(?P<year>20\d{2})[ \t]*(?:[-./]|년)[ \t]*(?P<month>\d{1,2})[ \t]*(?:[-./]|월)[ \t]*"
    r"(?P<day>\d{1,2})(?!\d)(?:[ \t]*일|\.)?"
    r"(?:[ \t]*\([월화수목금토일](?:요일)?\))?"
    r"(?:[ T]+(?:[01]?\d|2[0-3])(?::[0-5]\d(?::[0-5]\d)?|시(?:[ \t]*[0-5]?\d[ \t]*분)?))?"
    r"(?:[ \t]*\((?:한국시간|KST)\))?(?:[ \t]*까지)?"
    r"(?:[ \t]*[,;]?[ \t]*(?:시스템|온라인|전자|이메일|방문|우편)"
    r"(?:[ \t]*(?:접수|제출|신청))?[ \t]*기준으로)?)[ \t]*"
    r"(?:마감(?:되었습니다|됐습니다|하였습니다|했습니다)|종료(?:되었습니다|됐습니다))[.!]?$"
)


def normalize_deadline_presentation(text: str) -> str:
    """Keep the exact calendar/receipt facts without freezing a closure claim."""
    match = _FIXED_DEADLINE.fullmatch(text.strip())
    if match is None:
        return text
    try:
        date(*(int(match.group(part)) for part in ("year", "month", "day")))
    except ValueError:
        return text
    schedule = match.group("schedule").rstrip()
    if schedule.endswith("기준으로"):
        schedule = schedule[:-2]
    return schedule + ("입니다." if schedule.endswith("까지") else " 마감입니다.")


def has_calendar_date(text: str) -> bool:
    """Include incomplete dates, which must not fall back to a closure claim."""
    return bool(re.search(r"20\d{2}", text) or _PARTIAL_DATE.search(text))


def application_deadline(text: str, *, require_label: bool = False) -> date | None:
    """Read a deadline field, or only explicitly labelled dates in model prose.

    Missing years and unrelated dates remain unknown. A labelled analysis/event
    date can follow the deadline but cannot become a deadline itself.
    """
    text = _fixed_schedule(text)
    labels = list(_DEADLINE_LABEL.finditer(text))
    if any(
        label.group().startswith("마감")
        and _NON_APPLICATION_LABEL.search(text[:label.start()])
        for label in labels
    ):
        return None
    if labels:
        values = []
        role_boundaries = [_role_boundary(text, role) for role in _OTHER_DATE_ROLE.finditer(text)]
        boundaries = sorted([
            *(label.start() for label in labels),
            *(position for position in role_boundaries if position is not None),
        ])
        for label in labels:
            end = next((position for position in boundaries if position >= label.end()), len(text))
            value = _date_value(text[label.end():end])
            if value is None:
                return None
            values.append(value)
        return values[0] if len(set(values)) == 1 else None
    if require_label or _OTHER_DATE_ROLE.search(text):
        return None
    return _date_value(text)


_REVIEW_STEP = re.compile(r"투자\s*(?:적격\s*)?심사|KITIA", re.I)
_PROJECT_STEP = re.compile(r"과제|IRIS|사업\s*신청", re.I)
_KOREAN_RANGE = re.compile(
    r"(?:(?:연구개발|사업|과제|온라인|신규|신청서)\s*)*"
    r"(?:신청|접수|제출)(?:\s*(?:접수|기간))?\s*[은는]?\s*[:：]?\s*"
    r"(?P<year>20\d{2})년\s*(?P<month>\d{1,2})월\s*(?P<day>\d{1,2})일"
    r"(?:\s*\([월화수목금토일]\))?(?:\s*(?:오전|오후)?\s*\d{1,2}(?:시|:\d{2}))?"
    r"\s*(?:부터|[~∼～])\s*(?P<end_month>\d{1,2})월\s*(?P<end_day>\d{1,2})일"
    r"(?:\s*\([월화수목금토일]\))?(?:\s*(?P<time>(?:오전|오후)?\s*\d{1,2}(?:시|:\d{2})))?"
    r"\s*까지(?:입니다|이며|\s*(?:온라인\s*)?(?:신청|접수|제출)(?:합니다|입니다|받습니다))?[.]?"
)


_EDIT_ONLY = re.compile(
    r"저장(?:한|된|건|완료)|(?:수정|보완)(?:제출|기한|마감|기간)|(?:제출·)?수정(?:이)?불가"
)
_NEW_INTAKE = re.compile(
    r"(?:신규|추가|재)(?:모집|신청|접수)|(?:신청|접수)(?:기간|기한|연장|재개)|취소|또는|변경"
)


def primary_period(text: str) -> str:
    """Keep intake facts separate from instructions about already saved entries."""
    clauses = re.split(r"(?<=다\.)\s*|\n+|(?<=까지이며),\s*|(?<=까지)[,;]\s*", text.strip())
    if len(clauses) < 2:
        return text.strip()
    primary = []
    for clause in clauses:
        compact = re.sub(r"\s+", "", clause)
        if ("수정" in compact or "보완" in compact) and _EDIT_ONLY.search(compact):
            if not _NEW_INTAKE.search(compact) and not re.search(
                r"부터|[~∼～]|신청은|접수는|신청이가능|신청할수", compact
            ):
                continue
        primary.append(clause)
    if len(primary) < len(clauses) and any(has_calendar_date(c) for c in primary):
        return " ".join(primary)
    return text.strip()


def short_application_period(text: str) -> tuple[date, str] | None:
    """Inherit the start year only within one explicit, ordered application period."""
    match = _KOREAN_RANGE.fullmatch(primary_period(text))
    if not match:
        return None
    try:
        start = date(int(match["year"]), int(match["month"]), int(match["day"]))
        end = date(start.year, int(match["end_month"]), int(match["end_day"]))
    except ValueError:
        return None
    return (end, match["time"] or "") if end >= start else None


def _project_deadline(field: str) -> date | None:
    """Separate a project application from an independently dated investment review."""
    if _OPEN_END.search(field) or re.search(r"또는|택일|변경|연장|취소|중\s*하나", field):
        return None
    # Only decide if each clause has its own role and an unambiguous date.
    clauses = re.split(
        r"[,，\n]|(?<=다\.)\s*|(?<=까지)\s+(?=(?:KITIA\s*)?투자\s*(?:적격\s*)?심사)", field
    )
    projects, reviews = set(), set()
    for clause in clauses:
        if not has_calendar_date(clause):
            continue
        project, review = bool(_PROJECT_STEP.search(clause)), bool(_REVIEW_STEP.search(clause))
        if not review and re.search(r"신청\s*마감|접수\s*마감", clause):
            project = True
        if project == review or not re.search(r"까지|마감|접수|신청|기한", clause):
            return None
        day = application_deadline(clause)
        if day is None:
            return None
        (projects if project else reviews).add(day)
    if len(projects) != 1 or len(reviews) != 1:
        return None
    return next(iter(projects))


def resolve_application_deadline(field: str, reason: str) -> date | None:
    field = without_unknown_start(primary_period(field))
    period = short_application_period(field)
    if period:
        return period[0]
    if _REVIEW_STEP.search(field) and len(list(_DATE.finditer(field))) > 1:
        return _project_deadline(field)
    confirmed = application_deadline(field)
    if confirmed is not None:
        return confirmed
    inferred = application_deadline(reason, require_label=True)
    if inferred is None or not has_calendar_date(field):
        return inferred
    # A prose date may complete a matching yearless range end, but must not
    # choose between conflicting full dates or replace a malformed deadline.
    return inferred if _completes_partial_period(field, inferred) else None


def _completes_partial_period(text: str, endpoint: date) -> bool:
    matches = list(_DATE.finditer(text))
    if len(matches) != 1 or _OTHER_DATE_ROLE.search(text) or _OPEN_END.search(text):
        return False
    start = _calendar_date(matches[0])
    if start is None or endpoint < start:
        return False
    suffix = _DATE_SUFFIX.sub("", text[matches[0].end():], count=1)
    connector = _RANGE.match(suffix)
    if connector is None:
        return False
    suffix = suffix[connector.end():].lstrip()
    short_end = re.match(r"(\d{1,2})\s*(?:월|[-./])\s*(\d{1,2})(?!\d)(?:\s*일|\.)?", suffix)
    if short_end is None or has_calendar_date(suffix[short_end.end():]):
        return False
    return (endpoint.month, endpoint.day) == tuple(map(int, short_end.groups()))


def _role_boundary(text: str, role: re.Match[str]) -> int | None:
    # A role boundary requires an adjacent date, not a word such as "공고 변경".
    dates = list(_DATE.finditer(text[:role.start()]))
    if dates and not text[dates[-1].end():role.start()].strip():
        return dates[-1].start()
    tail = text[role.end():]
    separator = re.match(r"\s*(?:[은는이가]\s*)?[:：]?\s*", tail)
    return role.start() if _DATE.match(tail, separator.end()) else None


def single_event_date(text: str) -> date | None:
    """Event narration checks do not imply an application deadline."""
    matches = list(_DATE.finditer(text))
    return _calendar_date(matches[0]) if len(matches) == 1 else None


def _calendar_date(match: re.Match[str]) -> date | None:
    try:
        return date(*(int(part) for part in match.groups()))
    except ValueError:
        return None


def _date_value(text: str) -> date | None:
    matches = list(_DATE.finditer(text))
    if not 1 <= len(matches) <= 2:
        return None
    values = [_calendar_date(match) for match in matches]
    if any(value is None for value in values):
        return None
    # A short second endpoint or malformed extra date is not a complete range.
    remainder = _DATE.sub("", text)
    if has_calendar_date(remainder):
        return None
    tail = _WORD_DASH.sub("", text[matches[-1].end():])
    if _RANGE.search(tail):
        return None
    if len(matches) == 1:
        if "부터" in text[:matches[0].start()] or _OPEN_END.search(text):
            return None
        return values[0]
    bridge = text[matches[0].end():matches[1].start()]
    bridge = _DATE_SUFFIX.sub("", bridge, count=1)
    if not _RANGE.fullmatch(bridge.strip()):
        return None
    if values[1] < values[0]:
        return None
    return values[1]
