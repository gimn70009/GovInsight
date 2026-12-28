"""Follow advertised page numbers while keeping the configured board and search filters."""

import re
from urllib.parse import parse_qs, urlencode, urljoin, urlparse

PAGE_KEYS = ("pageIndex", "lcmspage", "pagerOffset", "page", "pageNo", "currentPage")
MSS_PAGE = re.compile(r"\bdoBbsFPag\(\s*['\"]?(\d{1,8})['\"]?\s*\)")
BOARD_KEYS = ("cbIdx", "boardMasterId", "bbsSeqNo", "board_id", "id", "menuId", "MenuId")


def stable_detail_url(url: str) -> str:
    # Storage uses the full URL as its key. Preserve the first-page URL when a post moves.
    parsed = urlparse(url)
    host = (parsed.hostname or "").removeprefix("www.")
    if host == "mcee.go.kr" and parsed.path == "/home/web/board/read.do":
        return re.sub(r"([?&]pagerOffset=)\d+(?=&|$)", r"\g<1>0", url)
    if host == "molit.go.kr" and parsed.path.endswith("/DTL.jsp"):
        return re.sub(r"([?&]lcmspage=)\d+(?=&|$)", r"\g<1>1", url)
    return url


def _number(value: str) -> int | None:
    return int(value) if re.fullmatch(r"[0-9]{1,9}", value) else None


def is_list_page(url: str, start_url: str) -> bool:
    target = urlparse(url)
    return target.path == urlparse(start_url).path and any(
        key in parse_qs(target.query) for key in PAGE_KEYS
    )


def next_page_url(current_url: str, links: list[dict]) -> str | None:
    current = urlparse(current_url)
    query = parse_qs(current.query, keep_blank_values=True)
    is_mss = (
        current.hostname in {"www.mss.go.kr", "mss.go.kr"}
        and current.path == "/site/smba/ex/bbs/List.do"
    )
    candidates = []
    for link in links:
        href = (link.get("href") or "").strip()
        action = MSS_PAGE.search(f"{link.get('onclick') or ''} {href}") if is_mss else None
        if action:
            params = {"pageIndex": [action[1]]}
        else:
            if not href or href.startswith("#"):
                continue
            target = urlparse(urljoin(current_url, href))
            if (target.scheme, target.netloc, target.path) != (
                current.scheme, current.netloc, current.path
            ):
                continue
            params = parse_qs(target.query)
            if any(k in params and k in query and params[k] != query[k] for k in BOARD_KEYS):
                continue

        for key in PAGE_KEYS:
            if key not in params:
                continue
            offset = key == "pagerOffset"
            old = _number(query.get(key, ["0" if offset else "1"])[0])
            new = _number(params[key][0])
            if new is None or old is None or new <= old:
                continue
            if not offset and new != old + 1:
                continue
            # Rebuild from the configured URL. Never carry over a site's session or redirect.
            updates = {key: [str(new)]}
            if offset and "maxPageItems" in params:
                size = _number(params["maxPageItems"][0])
                if not size or new != old + size:
                    continue
                updates["maxPageItems"] = [str(size)]
            url = current._replace(query=urlencode(query | updates, doseq=True), fragment="")
            candidates.append((new - old, url.geturl()))
    return min(candidates)[1] if candidates else None
