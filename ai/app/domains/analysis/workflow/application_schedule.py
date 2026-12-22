"""Resolve one application window for the entire analysis, including attached notices."""

import re
from dataclasses import dataclass
from datetime import date, time, timedelta, timezone

from app.domains.analysis.schemas.feasibility import NoticeFacts
from app.domains.analysis.schemas.request import AnalysisDocumentRequest
from app.domains.analysis.schemas.schedule import EARLY_WARNING, ApplicationSchedule, format_date
from app.domains.analysis.workflow.deadlines import (
    has_calendar_date,
    has_early_closure_warning,
    normalize_deadline_presentation,
    primary_period,
    resolve_application_deadline,
    without_unknown_start,
)
from app.domains.analysis.workflow.notice_scope import current_sources

_YEAR = r"(?:[’‘']?\s*(?:20)?\d{2})\s*[년./-]\s*"
_DAY = r"\d{1,2}\s*[월./-]\s*\d{1,2}(?!\d)\s*[일.]?(?:\s*\([월화수목금토일](?:요일)?\))?"
_TIME = r"(?:(?:오전|오후)\s*)?(?:[01]?\d|2[0-3])(?:시(?:\s*[0-5]?\d분)?|:[0-5]\d(?::[0-5]\d)?)"
_WINDOW = re.compile(
    rf"(?P<start>공고일로?|{_YEAR}{_DAY})\s*(?P<opening>{_TIME})?\s*"
    rf"(?:부터|[~∼～–—-])\s*(?P<end>(?:{_YEAR})?{_DAY})\s*(?:(?:,\s*)?(?P<closing>{_TIME}))?"
)
_LABEL = re.compile(r"(?:접수|신청|제출)\s*(?:기간|기한)\s*[)]?\s*[은는]?\s*[:：]?\s*")
_FIELD_WINDOW = re.compile(rf"\(?{_LABEL.pattern}{_WINDOW.pattern}\s*(?:까지)?(?:입니다)?[.]?")
_OTHER = re.compile(r"(?:투자\s*심사|사전|수정|보완|이의|서류|발표|평가)\s*$")
_EXCEPTION = re.compile(r"취소|조기\s*(?:마감|종료)(?:되었|됐|함|완료)|별도\s*공지|연장|변경|또는")
_SAVED_EDIT = re.compile(
    rf"(?:접수\s*)?마감일\s*(?P<cutoff>{_TIME})\s*이?전(?:까지)?에?\s*"
    rf"(?:임시\s*)?저장(?:한|된)\s*(?:과제|신청서|서류|건)(?:는|만|에\s*한(?:하여|해))?\s*"
    rf"(?:(?P<day>{_YEAR}{_DAY})|같은\s*날|당일)?\s*(?P<clock>{_TIME})\s*까지\s*"
    r"수정\s*제출(?:이?\s*가능(?!하지|하지는|하지도|하나)|할\s*수\s*있)"
)
_NO_EDITS = re.compile(r"(?:마감일|마감)\s*.{0,14}이후.{0,24}수정.{0,8}불가")


@dataclass(frozen=True)
class _Window:
    start: date
    end: date
    opening: time | None
    closing: time | None
    early: bool
    edit: tuple[date, time] | None
    edits_blocked: bool


def _day(text: str, year: int | None = None) -> date | None:
    parts = list(map(int, re.findall(r"\d+", text)))
    if len(parts) == 2 and year:
        parts.insert(0, year)
    if len(parts) != 3:
        return None
    try:
        return date(parts[0] + (2000 if parts[0] < 100 else 0), parts[1], parts[2])
    except ValueError:
        return None


def _time(value: str | None) -> time | None:
    if not value:
        return None
    hour, *minutes = map(int, re.findall(r"\d+", value))
    if "오전" in value or "오후" in value:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if "오후" in value else 0)
    return time(hour, *minutes)


def _saved_edit(text: str, end: date, closing: time | None) -> tuple[date, time] | None:
    """Only a later, explicitly allowed amendment of a pre-deadline save qualifies."""
    if closing is None:
        return None
    edits = set()
    for match in _SAVED_EDIT.finditer(text):
        if _time(match["cutoff"]) != closing:
            continue
        day = _day(match["day"]) if match["day"] else end
        clock = _time(match["clock"])
        if day and clock and (day, clock) > (end, closing):
            edits.add((day, clock))
    return next(iter(edits)) if len(edits) == 1 else None


def _source_windows(document: AnalysisDocumentRequest, sources: list[str]):
    published = document.published_at
    if published and published.tzinfo:
        published = published.astimezone(timezone(timedelta(hours=9)))
    for text in sources:
        if not text:
            continue
        for label in _LABEL.finditer(text):
            if _OTHER.search(text[max(0, label.start() - 16) : label.start()]):
                continue
            match = _WINDOW.match(text, label.end())
            if not match:
                continue
            start = _day(match["start"])
            if match["start"].startswith("공고일") and published:
                start = published.date()
            if not start:
                continue
            end = _day(match["end"], start.year)
            if end and start <= end:
                # Bind amendment instructions to this intake, not another period below it.
                tail = text[match.end() : match.end() + 1600]
                following = _LABEL.search(tail)
                if following:
                    tail = tail[: following.start()]
                closing = _time(match["closing"])
                yield _Window(
                    start,
                    end,
                    _time(match["opening"]),
                    closing,
                    has_early_closure_warning(tail[:100]),
                    _saved_edit(tail, end, closing),
                    bool(_NO_EDITS.search(tail)),
                )


def _unique(values):
    distinct = {v for v in values if v is not None}
    return next(iter(distinct)) if len(distinct) == 1 else None


_INTAKE = re.compile(r"(?:신청|접수|제출)(?:기간|기한|마감일?)")
_NOT_INTAKE = re.compile(r"승인|확인기간|수정|보완|저장|사전|투자심사|이의|발표|평가")
_AUDIENCES = {"중소기업": "SME", "중견기업": "MID_SIZED", "대기업": "LARGE"}
_NAMED = re.compile(
    r"^(?P<name>[^:：\t]{1,58}?)\s+(?:연구책임자\s*)?(?:온라인\s*)?"
    r"(?:신청|접수)(?:\s*(?:기간|기한|마감일?))?\s*[은는]?\s*[:：]?\s*(?=\d{4}[년./-])"
)
_END_ONLY = re.compile(rf"(?P<day>{_YEAR}{_DAY})\s*(?P<clock>{_TIME})?")


@dataclass(frozen=True)
class _Track:
    name: str
    audience: str
    start: date | None
    opening: time | None
    end: date
    closing: time | None


def _track(name: str, audience: str, value: str) -> _Track | None:
    if not name or len(name) > 65 or _NOT_INTAKE.search(name) or _EXCEPTION.search(value):
        return None
    value = value.replace("⏎", " ").strip()
    if window := _WINDOW.match(value):
        start = _day(window["start"])
        end = _day(window["end"], start.year) if start else None
        if start and end and start <= end:
            return _Track(name, audience, start, _time(window["opening"]), end,
                          _time(window["closing"]))
    elif match := _END_ONLY.fullmatch(value.removesuffix("입니다.").removesuffix("까지").strip()):
        if day := _day(match["day"]):
            return _Track(name, audience, None, None, day, _time(match["clock"]))
    return None


def _tracks(text: str):
    column = audience = None
    for line in text.splitlines():
        cells = [" ".join(c.replace("⏎", " ").split()) for c in line.split("\t")]
        if len(cells) == 1:
            column = audience = None
            if m := _NAMED.match(line.strip()):
                name = m["name"].strip("□◦ •")
                if name not in {"온라인", "신규", "사업", "과제", "연구책임자"}:
                    yield _track(name, name, line.strip()[m.end():])
            continue
        keys = [cell.replace(" ", "") for cell in cells]
        if not re.search(r"\d{4}[./년-]", line):
            candidates = [i for i, k in enumerate(keys) if _INTAKE.search(k)
                          and not _NOT_INTAKE.search(k)]
            column = candidates[0] if len(candidates) == 1 else None
            audience = next((i for i, k in enumerate(keys) if k in {
                "대상", "신청대상", "신청자격", "지원대상", "기업유형"
            }), None)
            continue
        if column and column < len(cells):
            name = " ".join(dict.fromkeys(c for c in cells[:column] if c))
            target = cells[audience] if audience is not None and audience < len(cells) else name
            yield _track(name, target, cells[column])


def _select_track(
    document: AnalysisDocumentRequest, tracks: set[_Track], today: date, windows: set[_Window]
) -> _Track | None:
    # A second, conflicting date for the same track is not a second program.
    if len({t.name for t in tracks}) != len(tracks):
        return None
    ends = {t.end for t in tracks}
    if any(w.end not in ends for w in windows):
        return None
    settings = document.evaluation_settings
    company = settings.data.company.type if settings else "UNKNOWN"
    eligible = []
    for track in tracks:
        target = track.audience.replace(" ", "")
        types = {kind for word, kind in _AUDIENCES.items() if word in target}
        if re.search(r"중소[·ㆍ,/및]중견기업", target):
            types.add("SME")
        if company != "UNKNOWN" and types and company not in types:
            continue
        if company in _AUDIENCES.values() and re.search(r"(?:대학|연구기관)(?:전용|만)", target):
            continue
        eligible.append(track)
    if not eligible:
        return None
    future = [t for t in eligible if t.end >= today]

    def key(t: _Track):
        return t.end, t.closing or time.max, t.name

    return min(future, key=key) if future else max(eligible, key=key)


_STEP_LABELS = {
    "APPLICATION": r"신청|접수|제출",
    "SURVEY": r"수요조사|제안|접수|제출",
    "APPEAL": r"이의신청|이의제기",
    "PRELIMINARY": r"사전|예비접수",
}
_SECONDARY_STEP = re.compile(
    r"사전(?:수요|신청|접수)|예비접수|투자(?:적격)?심사|기관승인|수정제출|이의신청|이의제기"
)
_PRIMARY_STEP = re.compile(r"(?:본|정식|신규|연구개발과제|사업)(?:신청|접수)")
_FUTURE_ANNOUNCEMENT = re.compile(
    r"(?:신규|향후|후속|차기).{0,18}(?:공고|공모).{0,28}(?:예정|계획)"
)


def _application_source(source: str) -> str:
    """Remove only secondary date spans, including rows below a separate table heading."""
    kept = []
    offset = 0
    for label in _LABEL.finditer(source):
        period = _WINDOW.match(source, label.end())
        if not period:
            continue
        before = source[max(offset, label.start() - 180):label.start()]
        # A schedule row may just say '신청기간'. Read its table caption, but
        # never carry a previous table's purpose across a new section.
        if "[표]" in before and before.rfind("[표]") > before.rfind("[/표]"):
            caption, header = before.rsplit("[표]", 1)
            context = caption.rsplit("[/표]", 1)[-1] + header
        else:
            context = before.rsplit("[/표]", 1)[-1].rstrip(" \n\t(ㅇ◦▪□")[-32:]
        context = re.split(r"[□■]|(?<=다\.)\s+", context)[-1]
        key = re.sub(r"\s+", "", context + label[0])
        secondary = list(_SECONDARY_STEP.finditer(key))
        primary = list(_PRIMARY_STEP.finditer(key))
        if secondary and (not primary or secondary[-1].start() > primary[-1].start()):
            if re.search(r"불필요|필요없|생략|면제", key[secondary[-1].end():]):
                continue
            kept.append(source[offset:period.start()])
            kept.append("\n")
            offset = period.end()
    kept.append(source[offset:])
    return "".join(kept)


def _quoted_end(notice: NoticeFacts, sources: list[str]) -> set[tuple[date, time | None]]:
    """Only the active step can supply an end date, never an approval or amendment."""
    if notice.action not in _STEP_LABELS:
        return set()
    result = set()
    compact_sources = [re.sub(r"\s+", "", source) for source in sources]
    for event in notice.dates:
        if event.step != notice.action:
            continue
        text = " ".join(event.quote.split())
        key = re.sub(r"\s+", "", text)
        if not re.search(_STEP_LABELS[event.step], key) or _EXCEPTION.search(key):
            continue
        if re.search(r"승인|보완|수정|저장|사업기간|평가일", key):
            continue
        if event.step == "APPLICATION" and _NOT_INTAKE.search(key):
            continue
        if not any(key in source for source in compact_sources):
            continue
        if not re.search(r"마감|기한|까지|기간|[~∼～]", key):
            continue
        end = resolve_application_deadline(text, "")
        if not end and (window := _WINDOW.search(text)):
            start = _day(window["start"])
            if start and len(list(_END_ONLY.finditer(text))) <= 2:
                end = _day(window["end"], start.year)
                if end and end < start:
                    continue
        if end:
            clocks = [
                _time(m["clock"]) for m in _END_ONLY.finditer(text)
                if _day(m["day"], end.year) == end
            ]
            if period := _WINDOW.search(text):
                clocks = [_time(period["closing"])]
            result.add((end, _unique(clocks)))
    return result


def _application_clauses(text: str) -> str:
    """Filter standalone secondary steps only when the main intake has a dated source."""
    keep = []
    for clause in re.split(r"(?<=다\.)\s*|\n+", text):
        key = re.sub(r"\s+", "", clause)
        if (
            "\t" not in clause and (has_calendar_date(clause) or _WINDOW.search(clause))
            and _SECONDARY_STEP.search(key[:20])
            and not re.search(r"(?:신규|본|정식)(?:신청|접수)|마감일|저장", key)
        ):
            continue
        keep.append(clause)
    return "\n".join(keep)


def _consistent_field(field: str, end: date) -> bool:
    # A repeated deadline for several channels or a note about the unknown
    # clock time cannot invalidate the date. Keep conflicting dates unresolved.
    if re.search(r"상시|미정|소진|개별|취소|연장|변경|별도\s*공지", field):
        return False
    for part in re.split(r"(?<=다\.)\s*|\n+", field):
        if has_calendar_date(part):
            if window := _WINDOW.search(part):
                start = _day(window["start"])
                if (
                    not start or start > end or _day(window["end"], start.year) != end
                    or has_calendar_date(part[:window.start()] + part[window.end():])
                ):
                    return False
                continue
            dates = list(_END_ONLY.finditer(part))
            if not dates or any(_day(item["day"]) != end for item in dates):
                return False
            if re.search(r"부터|[~∼～]", part):
                return False
    return True


def resolve_schedule(
    document: AnalysisDocumentRequest, field: str, reason: str, today: date,
    *, scoring: bool = False, notice: NoticeFacts | None = None,
) -> ApplicationSchedule:
    unknown = ApplicationSchedule(status="UNKNOWN")
    primary = primary_period(field)
    if _EXCEPTION.search(primary):
        return unknown
    sources = current_sources(document)
    if scoring and notice and notice.action == "APPLICATION":
        sources = [_application_source(source) for source in sources]
    dates = _quoted_end(notice, sources) if scoring and notice and notice.dates else set()
    if dates and notice and notice.action == "APPLICATION":
        primary = _application_clauses(primary)
    if dates and notice and notice.action == "SURVEY":
        # A forecast for the follow-up call is not a second survey deadline.
        primary = " ".join(
            clause for clause in re.split(r"(?<=다\.)\s*|\n+", primary)
            if not _FUTURE_ANNOUNCEMENT.search(re.sub(r"\s+", "", clause))
            or re.search(r"신청|접수|제출|마감", clause)
        )
    windows = set(_source_windows(document, sources))
    tracks = {row for text in sources for row in _tracks(text) if row}
    selected = None
    if len(tracks) > 1:
        selected = _select_track(document, tracks, today, windows)
        if not selected:
            return unknown
    source_end = _unique(w.end for w in windows)
    # Generated urgency prose never chooses a deadline over an explicit source window.
    stated = resolve_application_deadline(
        primary, reason if has_calendar_date(primary) or not windows else ""
    )
    match = _WINDOW.search(primary)
    start = opening = closing = None
    if not stated and match and _FIELD_WINDOW.fullmatch(primary):
        start = _day(match["start"])
        if start:
            stated = _day(match["end"], start.year)
    if selected:
        start, opening = selected.start, selected.opening
        closing = selected.closing
        stated = source_end = selected.end
        match = None
        windows = {w for w in windows if w.end == selected.end and w.start == start}
    if scoring and not selected:
        cited = {day for day, _ in dates}
        if len(cited) > 1 or (source_end and cited and source_end not in cited):
            return unknown
        verified = source_end or _unique(cited)
        if stated and verified and stated != verified:
            return unknown
        if not stated and verified and _consistent_field(primary, verified):
            stated = verified
        if dates:
            closing = _unique(clock for _, clock in dates)
    if not stated and (has_calendar_date(primary) or re.search("상시|미정|소진|개별", primary)):
        return unknown
    if windows and (not source_end or (stated and source_end != stated)):
        return unknown
    end = source_end or stated
    if not end:
        return unknown
    if match:
        start = _day(match["start"])
        if not start or _day(match["end"], start.year) != end or start > end:
            return unknown
        opening, closing = _time(match["opening"]), _time(match["closing"])
    elif not selected:
        for item in re.finditer(rf"(?P<day>{_YEAR}{_DAY})\s*(?P<clock>{_TIME})", primary):
            if _day(item["day"]) == end:
                closing = _time(item["clock"])
    early = has_early_closure_warning(primary)
    edit = None
    if windows:
        start = _unique([start, *(w.start for w in windows)])
        if any(w.opening for w in windows):
            opening = _unique(w.opening for w in windows)
        if not start:
            opening = None
        if any(w.closing for w in windows):
            closing = _unique(w.closing for w in windows)
        early |= any(w.early for w in windows)
        if closing and not any(w.edits_blocked for w in windows):
            edit = _unique(w.edit for w in windows if w.closing == closing)
    if today > end:
        status = "CLOSED"
    elif start and today < start:
        status = "UPCOMING"
    elif not start or today in (start, end) or early:
        status = "DEADLINE_ONLY"
    else:
        status = "OPEN"
    return ApplicationSchedule(
        status=status,
        track=selected.name if selected else "",
        start=start,
        opening=opening,
        end=end,
        closing=closing,
        early=early,
        edit_deadline_date=edit[0] if edit else None,
        edit_deadline_time=edit[1] if edit else None,
        requires_prior_save=bool(edit),
    )


def current_intake_tense(sentence: str, schedule: ApplicationSchedule) -> str:
    """Change only duties tied to the resolved current closing date."""
    day = schedule.end
    if not day or schedule.status not in {"OPEN", "UPCOMING", "DEADLINE_ONLY"}:
        return sentence
    if not re.search(r"신청|접수|제출", sentence) or re.search(
        r"지난|전년도|사전\s*접수|수정\s*제출|투자\s*심사|승인|조기\s*마감", sentence
    ):
        return sentence
    matches = re.finditer(
        rf"(?<!\d)(?:(?P<year>20\d{{2}})\s*[년./-]\s*)?0?{day.month}\s*[월./-]\s*"
        rf"0?{day.day}(?!\d)\s*일?",
        sentence,
    )
    for match in matches:
        if match["year"] and int(match["year"]) != day.year:
            continue
        tail = sentence[match.end():]
        if re.search(r"\d{1,2}\s*월|\d{4}[.-]", tail):
            continue
        tail = re.sub(r"해야\s*했습니다", "해야 합니다", tail)
        tail = re.sub(r"해야\s*했으며", "해야 하며", tail)
        return sentence[:match.end()] + tail.replace("까지였습니다.", "까지입니다.")
    return sentence


def present_schedule(field: str, schedule: ApplicationSchedule) -> str:
    if not schedule.end:
        return field
    original = field = normalize_deadline_presentation(field)
    if schedule.start:
        field = without_unknown_start(field)
    field = " ".join(current_intake_tense(s, schedule) for s in re.split(r"(?<=다\.)\s+", field))
    if schedule.track:
        # Keep all labeled application and approval deadlines in the summary.
        return field if has_calendar_date(field) else schedule.notice
    if schedule.start and (
        not has_calendar_date(field)
        or (_FIELD_WINDOW.fullmatch(field) and not re.search(r"20\d{2}", field))
    ):
        field = f"신청 기간은 {schedule.start_text}부터 {schedule.end_text}까지입니다."
    elif (
        schedule.start
        and not _WINDOW.search(field)
        and len(re.findall(r"20\d{2}\s*년", field)) == 1
        and not re.search(r"투자\s*심사|KITIA|마감일|기한은", primary_period(field))
        and ("까지" in field or re.search(r"에\s*마감됩니다", field))
    ):
        # Keep the original applicant, channel and receipt instructions.
        field = re.sub(r"에\s*마감됩니다", "까지입니다", field, count=1)
        field = re.sub(
            r"(?<!\d)20\d{2}(?=\s*년)",
            lambda m: schedule.start_text + "부터 " + m[0],
            field,
            count=1,
        )
    if schedule.edit_deadline_date and schedule.edit_deadline_time and "수정" not in field:
        until = format_date(schedule.edit_deadline_date, schedule.edit_deadline_time)
        field += f" 접수 마감 전에 저장한 건만 {until}까지 수정 제출할 수 있습니다."
    if schedule.early and not has_early_closure_warning(field):
        field += " " + EARLY_WARNING
    return field if len(field) <= 300 else original
