import asyncio
from datetime import datetime
from urllib.parse import parse_qs, urlparse

import pytest
from playwright.async_api import async_playwright

from app.domains.monitoring.collectors import playwright_collector
from app.domains.monitoring.collectors.pagination import next_page_url, stable_detail_url
from app.domains.monitoring.collectors.playwright_collector import PlaywrightCollector
from app.domains.monitoring.schemas.collection_result import CollectionSourceResultRequest
from app.domains.monitoring.schemas.request import MonitoringSourceRequest
from tests.domains.monitoring.test_mss_collector import LIST_URL, _detail, _list_row


@pytest.mark.parametrize(("start", "href", "expected"), [
    ("https://www.motir.go.kr/kor/article/A", "?pageIndex=2", "pageIndex=2"),
    ("https://www.msit.go.kr/bbs/list.do?bbsSeqNo=100&pageIndex=1",
     "/bbs/list.do?bbsSeqNo=100&pageIndex=2", "bbsSeqNo=100&pageIndex=2"),
    ("https://mcee.go.kr/home/web/board/list.do?menuId=10524",
     "/home/web/board/list.do;jsessionid=test?maxPageItems=10&pagerOffset=10",
     "menuId=10524&pagerOffset=10&maxPageItems=10"),
    ("https://www.moel.go.kr/info/list.do", "?pageIndex=2", "pageIndex=2"),
    ("https://www.molit.go.kr/USR/BORD0201/m_69/LST.jsp?id=N01_B",
     "./LST.jsp?id=N01_B&lcmspage=2 ", "id=N01_B&lcmspage=2"),
    ("https://www.kiat.or.kr/front/board/boardContentsListPage.do?board_id=90",
     "?pageNo=2", "board_id=90&pageNo=2"),
])
def test_numbered_links_preserve_board_filters(start, href, expected):
    assert next_page_url(start, [{"href": href}]) == start.split("?")[0] + "?" + expected


def test_never_follow_unrelated_or_backward_links():
    assert next_page_url(LIST_URL, [
        {"href": "https://other.example/site/smba/ex/bbs/List.do?pageIndex=2"},
        {"href": "/other?pageIndex=2"}, {"href": "?cbIdx=86&pageIndex=2"},
        {"href": "?pageIndex=1"}, {"href": "?pageIndex=11"},
        {"onclick": "doBbsFView(310,2,3,4)"},
    ]) is None
    assert next_page_url(LIST_URL, [{"href": "javascript:doBbsFPag('2')"}]) == (
        LIST_URL + "&pageIndex=2"
    )


def test_detail_key_stays_stable_when_posts_move_between_pages():
    url = "https://mcee.go.kr/home/web/board/read.do?boardId=42&pagerOffset=10&menuId=1"
    assert stable_detail_url(url) == url.replace("pagerOffset=10", "pagerOffset=0")
    url = "https://www.molit.go.kr/USR/BORD0201/m_69/DTL.jsp?idx=12&lcmspage=3"
    assert stable_detail_url(url) == url[:-1] + "1"


def collect(pages, limit=20, failed_detail=None):
    async def scenario():
        lists = []
        details = []

        async def respond(route):
            resource = urlparse(route.request.url)
            query = parse_qs(resource.query)
            if resource.path.endswith("/List.do"):
                assert query["cbIdx"] == ["310"]
                n = int(query.get("pageIndex", ["1"])[0])
                lists.append(n)
                posts = pages[n - 1]
                if posts is None:
                    return await route.fulfill(status=404)
                rows = "".join(_list_row(310, post) for post in posts)
                rows = rows.replace("2026.10.08", f"2026.10.{n:02}")
                body = f"<table>{rows}</table>"
                if n < len(pages):
                    body += (f'<a href="javascript:;" onclick="doBbsFPag({n + 1});'
                             f'return false;">{n + 1}</a>')
            elif resource.path.endswith("/View.do"):
                post = query["bcIdx"][0]
                details.append(int(post))
                if int(post) == failed_detail:
                    return await route.fulfill(status=404)
                body = _detail(post)
            else:
                return await route.abort()
            await route.fulfill(body=body, content_type="text/html; charset=utf-8")

        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(headless=True)
            try:
                context = await browser.new_context()
                await context.route("**/*", respond)
                source = MonitoringSourceRequest(
                    source_id=7, organization_name="중소벤처기업부", board_name="사업공고",
                    list_url=LIST_URL, url_include_pattern="/site/smba/ex/bbs/View.do",
                    detail_fetch_count=limit,
                )
                result = await PlaywrightCollector()._collect_source(context, source)
                return result, lists, details
            finally:
                await browser.close()

    return asyncio.run(scenario())


def test_mss_twenty_from_two_pages_without_excess_requests():
    result, lists, details = collect([range(1, 11), range(11, 21), range(21, 31)])
    assert lists == [1, 2]
    assert details == list(range(1, 21))
    assert result.succeeded and result.shortfall is None
    assert len(result.documents) == 20
    assert result.documents[-1].published_at == datetime(2026, 10, 2)


def test_pinned_posts_are_read_once_and_next_page_fills_remaining_slots():
    result, lists, details = collect([[1, 2, 3], [1, 4, 5], [1, 6, 7]], 6)
    assert lists == [1, 2, 3]
    assert details == list(range(1, 7))
    assert result.shortfall is None


@pytest.mark.parametrize(("pages", "failed_detail", "reason"), [
    ([[1, 2]], None, "NO_MORE_PAGES"),
    ([[1, 2], [2, 1], [3]], None, "REPEATED_PAGE"),
    ([[1, 2], None], None, "PAGE_ERROR"),
    ([[1, 3, 2]], 3, "DETAIL_ERROR"),
])
def test_partial_success_preserves_results_and_reports_why(pages, failed_detail, reason):
    result, lists, _ = collect(pages, 3, failed_detail)
    assert len(lists) <= 2
    payload = CollectionSourceResultRequest.from_collected(result).model_dump(by_alias=True)
    assert payload["status"] == "COMPLETED"
    assert payload["shortfall"] == {"requestedCount": 3, "reason": reason}
    assert [item["externalDocumentId"] for item in payload["documents"]] == ["1", "2"]


def test_page_limit_stops_list_traversal(monkeypatch):
    monkeypatch.setattr(playwright_collector, "MAX_LIST_PAGES", 1)
    result, lists, details = collect([[1], [2]], 2)
    assert result.shortfall.reason == "PAGE_LIMIT"
    assert lists == details == [1]


@pytest.mark.parametrize("pager", [
    '<div class="paging"><button onclick="go_Page(2)">2</button></div>',
    '<div class="page"><div class="paging_area"><a href="javascript:go_Page(2)">2</a></div></div>',
])
def test_dynamic_pager_waits_for_changed_kiat_links(pager):
    async def scenario():
        source = MonitoringSourceRequest(
            source_id=6, organization_name="한국산업기술진흥원", board_name="사업공고",
            list_url="https://www.kiat.or.kr/front/board/boardContentsListPage.do?board_id=90",
            url_include_pattern="/front/board/boardContentsView.do", detail_fetch_count=20,
        )
        html = """
        <div id="contentsList"></div>
        <button onclick="throw Error()">2</button>
        PAGER
        <script>
        function render(page) {
            const rows = Array.from({length: 15}, (_, i) => {
                const id = (page - 1) * 15 + i + 1;
                return `<a href="javascript:contentsView('${id}')">공고 ${id}</a>`;
            });
            document.querySelector("#contentsList").innerHTML = rows.join("");
        }
        render(1);
        function go_Page(page) {
            setTimeout(() => render(page), 100);
        }
        </script>
        """.replace("PAGER", pager)
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            try:
                page = await browser.new_page()
                await page.route("**/*", lambda route: route.fulfill(
                    body=html, content_type="text/html; charset=utf-8",
                ))
                targets, reason = await PlaywrightCollector()._list_targets(page, source)
                assert reason == "COMPLETE"
                ids = [parse_qs(urlparse(url).query)["contents_id"][0] for url in targets]
                assert ids == [str(n) for n in range(1, 21)]
            finally:
                await browser.close()

    asyncio.run(scenario())
