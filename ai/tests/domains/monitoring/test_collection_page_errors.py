import asyncio

import pytest
from playwright.async_api import async_playwright

from app.domains.monitoring.collectors.playwright_collector import PlaywrightCollector
from app.domains.monitoring.schemas.collected_document import SourceCollectionResult
from app.domains.monitoring.schemas.request import MonitoringSourceRequest

DETAIL_URL = "https://mcee.go.kr/home/web/board/read.do?boardId=42"
LIST_URL = "https://mcee.go.kr/home/web/board/list.do?boardMasterId=39"
VALID = """
<html><head><title>공고 상세</title></head><body>
<div id="boardTableWrapper"><header>오류 분석 기술 지원사업</header>
<div class="view_con">신청 안내 본문</div></div>
<a href="/files/notice.pdf">공고문.pdf</a></body></html>
"""
ERROR = "<html><head><title>Error</title></head><body><h1>Error</h1></body></html>"
LIST = '<html><title>공지 목록</title><a href="/home/web/board/read.do?boardId=42">공고</a></html>'


def collect(responses, *, from_list=False, list_responses=None):
    async def run():
        counts = {"detail": 0, "list": 0}
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(headless=True)

            async def route_request(route):
                kind = "list" if "list.do" in route.request.url else "detail"
                choices = (list_responses or [(200, LIST)]) if kind == "list" else responses
                status, body = choices[min(counts[kind], len(choices) - 1)]
                counts[kind] += 1
                await route.fulfill(
                    status=status, content_type="text/html; charset=utf-8", body=body,
                )

            context = await browser.new_context()
            await context.route("**/*", route_request)
            try:
                if not from_list:
                    page = await context.new_page()
                    try:
                        document = await PlaywrightCollector()._collect_document(page, DETAIL_URL)
                        result = SourceCollectionResult(source_id=1, documents=[document])
                    except ValueError as exception:
                        result = SourceCollectionResult(source_id=1, error_message=str(exception))
                    return result, counts
                result = await PlaywrightCollector()._collect_source(
                    context,
                    MonitoringSourceRequest(
                        source_id=1, organization_name="테스트 기관", board_name="공고",
                        list_url=LIST_URL if from_list else DETAIL_URL,
                        detail_fetch_count=1, url_include_pattern="/home/web/board/read.do",
                    ),
                )
                return result, counts
            finally:
                await browser.close()

    return asyncio.run(run())


@pytest.mark.parametrize("from_list", [False, True])
@pytest.mark.parametrize("status", [200, 503])
def test_transient_error_retries_and_collects_actual_document(from_list, status):
    result, counts = collect([(status, ERROR), (200, VALID)], from_list=from_list)
    assert result.succeeded
    assert counts["detail"] == 2
    assert result.documents[0].title == "오류 분석 기술 지원사업"
    assert result.documents[0].content_text == "신청 안내 본문"
    assert len(result.documents[0].attachments) == 1


def test_persistent_error_is_not_stored_as_document():
    result, counts = collect([(200, ERROR)])
    assert not result.succeeded
    assert result.documents == []
    assert "오류 페이지" in result.error_message
    assert counts["detail"] == 2


def test_non_transient_http_error_does_not_retry_or_extract_even_valid_looking_html():
    result, counts = collect([(404, VALID)])
    assert not result.succeeded
    assert result.documents == []
    assert "404" in result.error_message
    assert counts["detail"] == 1


def test_empty_document_is_rejected_but_attachment_only_document_is_valid():
    empty = (
        '<html><title>공고</title><div id="boardTableWrapper"><header>공고</header></div></html>'
    )
    result, counts = collect([(200, empty)])
    assert not result.succeeded
    assert result.documents == []
    assert counts["detail"] == 2
    result, counts = collect([(200, empty + '<a href="/files/notice.pdf">공고문.pdf</a>')])
    assert result.succeeded
    assert len(result.documents[0].attachments) == 1
    assert counts["detail"] == 1


def test_error_list_is_retried_instead_of_reporting_empty_success():
    result, counts = collect(
        [(200, VALID)], from_list=True, list_responses=[(200, ERROR), (200, LIST)],
    )
    assert result.succeeded
    assert len(result.documents) == 1
    assert counts == {"list": 2, "detail": 1}


def test_molit_poster_only_notice_keeps_image_but_rejects_empty_or_decorative_pages():
    async def run():
        url = "https://www.molit.go.kr/USR/BORD0201/m_69/DTL.jsp?id=N01_B&idx=1"
        html = """
        <div class="bd_view"><h4>당첨자 발표</h4><div class="bd_view_cont">
          <img src="/poster.jpg" alt="당첨자 발표"><img src="/poster.jpg">
          <img src="/icon.png"><img src="/broken.jpg"><img hidden src="/hidden.jpg">
          <img src="https://other.example/outside.png">
          <img src="/brand-logo.png"><img alt="기관 로고" src="/brand.png">
        </div></div>
        """

        async def respond(route):
            if route.request.url == url:
                return await route.fulfill(body=html, content_type="text/html; charset=utf-8")
            if route.request.url.endswith("broken.jpg"):
                return await route.fulfill(status=404)
            size = 16 if route.request.url.endswith("icon.png") else 800
            await route.fulfill(
                content_type="image/svg+xml",
                body=f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}"/>',
            )

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            try:
                page = await browser.new_page()
                await page.route("**/*", respond)
                collector = PlaywrightCollector()
                doc = await collector._collect_document(page, url)
                assert doc.content_text is None
                assert doc.attachments[0].is_body_image
                assert [file.download_url for file in doc.attachments] == [
                    "https://www.molit.go.kr/poster.jpg"
                ]
                await page.locator("img[src='/poster.jpg']").evaluate_all(
                    "images => images.forEach(img => img.remove())"
                )
                with pytest.raises(ValueError, match="본문과 첨부파일"):
                    await collector._extract_document(page, url)
            finally:
                await browser.close()

    asyncio.run(run())
