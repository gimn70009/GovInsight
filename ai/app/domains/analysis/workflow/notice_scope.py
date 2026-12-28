"""Keep current participation evidence separate from reference sheets and other stages."""

import re

from app.domains.analysis.schemas.request import AnalysisDocumentRequest

_MEMBER = re.compile(r"\[(파일|시트)\s*:\s*([^\n\]]{1,300})\]")
_SCORE_MEMBER = re.compile(r"\[(파일|시트)\s*:\s*((?:[^\n\[\]]|\[[^\n\[\]]{1,100}\]){1,300})\]")
_FORM_OR_LAW = re.compile(
    r"(?:동의서|서약서|확약서|작성요령|작성지침|작성가이드|관련법(?:규|령|률)|관련규정)|"
    r"(?:양식|서식)(?:제?\d+|모음|[._\]]|$)|"
    r"(?:신청서|사업계획서|연구개발계획서)(?:양식|서식|견본|\.|$)|"
    r"(?:시행령|시행규칙)(?:\.|$)"
)
_REFERENCE_ROW = re.compile(
    r"(?:세부)?사업명.{0,140}(?:연구개발)?과제번호|연구개발과제특성반영지표|"
    r"제\d+조(?:의\d+)?정의|이(?:법|영|규칙)에서사용하는용어의뜻|"
    r"(?:r&d|연구개발)(?:정보)?포털.{0,60}(?:신청|접수|제출|로그인)"
)


_REFERENCE = re.compile(
    r"(?:산업|기술|업종|표준|품목)분류(?:표|코드|체계)|(?:참고용?|별첨)분류표|"
    r"작성(?:예시|사례|견본)|작성샘플|예시(?:양식|서식)|trl평가지표|"
    r"(?:전년도|지난해)(?:공고|모집|사업)|^(?:분류표|코드표)(?:\.|$)"
)
_YEAR = re.compile(r"(?<!\d)(20\d{2})\s*년")
_BASE_YEAR = re.compile(
    r"(?<!\d)[’‘']?((?:20)?\d{2})년(?:도)?"
    r"(?:(?:사업|공고|지원)?기준|(?:사업개요|사업공고|모집공고|지원분야|선정사례)[:：]?$)"
)
_PAST = re.compile(
    r"(?:전년도|지난해|작년)(?:사업|공고|선정|모집|지원|과업|참여|신청|접수)|"
    r"과거(?:사업|선정|사례)|종전공고"
)
_LATER = re.compile(
    r"(?:향후|추후|후속)(?:공모|공고|지원과제|연구과제|과제|사업|공동연구|연구개발|추진일정)"
)
# Also handle portal bodies flattened into one line. Do not split numeric calendar dates.
_BOUNDARY = re.compile(
    r"\n|(?=[□■])|(?<=\s)(?=\d{1,2}[.)]\s*[가-힣])|(?<=다\.)\s+"
)
_SECTION = re.compile(r"^(?:[□■]|[0-9]{1,2}[.)][가-힣]|[가-하]\.[가-힣])")
_NEW_CHAPTER = re.compile(
    r"^(?:[□■]|\d{1,2}\.[가-힣]|(?:이번|금번|본)수요조사(?:대상|서제출|내용|분야))"
)
_CURRENT = re.compile(r"^(?:금번|이번|현재|금년도|올해|본수요조사)")


def _compact(value: str) -> str:
    return re.sub(r"[\s⏎()（）·]", "", value).casefold()


def _reference_file(name: str) -> bool:
    key = _compact(re.split(r"[/\\]", name)[-1])
    return bool(_FORM_OR_LAW.search(key) and not re.search(
        r"공고문|과업지시서|제안요청서|품목개요서|기술개요서|rfp", key
    ))


def _sections(text: str, year: int | None, survey: bool) -> str:
    kept = []
    skip = False
    background = False
    table = False
    for part in _BOUNDARY.split(text):
        key = _compact(part)
        if not key:
            continue
        if "[/표]" in key:
            table = False
        if "[표]" in key:
            table = True
        if not table and (_NEW_CHAPTER.search(key) or key.startswith("[문서전체텍스트")):
            background = False
        if not table and (
            _SECTION.search(key) or _CURRENT.search(key) or (year and key.startswith(f"{year}년"))
        ):
            skip = False
        if survey and re.match(r"^(?:[□■]|\d+[.)])?관련사업", key):
            background = True
        if background:
            continue
        base = _BASE_YEAR.search(key)
        historical = base and year and 2000 + int(base[1]) % 100 < year
        if historical or _PAST.search(key) or _LATER.search(key) or _REFERENCE.search(key):
            # A note inside an otherwise current paragraph does not own the rest of the file.
            if not table and (
                _SECTION.search(key) or key.endswith("기준")
                or (len(key) < 50 and not key.endswith(("다.", "니다", "다。")) and ":" not in key)
            ):
                skip = True
            continue
        if skip:
            continue
        kept.append(part)
    return "\n".join(kept)


def current_sources(document: AnalysisDocumentRequest, *, preferences: bool = False) -> list[str]:
    """Return only searchable excerpts. Never join quotes across files or worksheets."""
    match = _YEAR.search(document.title)
    year = int(match[1]) if match else None
    survey = "수요조사" in _compact(document.title)
    sources = [("", document.content_text)]
    sources.extend((a.file_name, a.extracted_text) for a in document.attachments)
    result = []
    markers = _SCORE_MEMBER if preferences else _MEMBER

    def append_excerpt(text: str) -> None:
        excerpt = _sections(text, year, survey)
        if preferences:
            # Do not let an exact quote bridge an excluded form row.
            result.extend(re.split(r"\n{2,}", "\n".join(
                "" if _REFERENCE_ROW.search(_compact(line)) else line
                for line in excerpt.splitlines()
            )))
        else:
            result.append(excerpt)

    for name, raw in sources:
        if not raw or _REFERENCE.search(_compact(name)):
            continue
        member_excluded = preferences and _reference_file(name)
        sheet_excluded = False
        offset = 0
        for marker in markers.finditer(raw):
            if not (member_excluded or sheet_excluded):
                append_excerpt(raw[offset:marker.start()])
            excluded = bool(_REFERENCE.search(_compact(marker[2]))) or (
                preferences and _reference_file(marker[2])
            )
            if marker[1] == "파일":
                member_excluded, sheet_excluded = excluded, False
            else:
                sheet_excluded = excluded
            offset = marker.end()
        if not (member_excluded or sheet_excluded):
            append_excerpt(raw[offset:])
    return list(dict.fromkeys(source for source in result if source.strip()))


def operating_budget_rows(document: AnalysisDocumentRequest):
    """An expense definition in a plan can document operator costs, not applicant tasks."""
    for attachment in document.attachments:
        name = _compact(attachment.file_name)
        if "사업계획서" not in name or _REFERENCE.search(name) or not _reference_file(name):
            continue
        if re.search(r"동의서|서약서|작성요령|작성지침|작성가이드|\.zip$", name):
            continue
        for row in (attachment.extracted_text or "").splitlines():
            key = _compact(row)
            if (
                "\t" in row and "운영비" in key and "인건비" in key
                and not re.search(r"예시|견본|샘플|예정", key)
            ):
                yield " ".join(row.split())
