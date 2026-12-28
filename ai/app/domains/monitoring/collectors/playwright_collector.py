import asyncio
import json
import logging
import re
from datetime import datetime
from urllib.parse import urljoin, urlparse

from playwright.async_api import Browser, Error, Page, async_playwright
from playwright.async_api import TimeoutError as PlaywrightTimeoutError

from app.domains.monitoring.collectors.pagination import (
    is_list_page,
    next_page_url,
    stable_detail_url,
)
from app.domains.monitoring.collectors.site_profiles import (
    DEFAULT_PROFILE,
    SiteProfile,
    get_site_profile,
    is_direct_document_url,
    resolve_download_url,
    resolve_link_target,
)
from app.domains.monitoring.collectors.url_filter import (
    extract_external_document_id,
    select_document_urls,
)
from app.domains.monitoring.file_names import normalize_attachment_file_name
from app.domains.monitoring.schemas.collected_document import (
    CollectedAttachment,
    CollectedDocument,
    CollectionShortfall,
    SourceCollectionResult,
)
from app.domains.monitoring.schemas.request import MonitoringSourceRequest

MAX_LIST_PAGES = 100
PAGE_TIMEOUT_MS = 10_000
PAGE_ATTEMPTS = 2
PAGE_RETRY_DELAY_SECONDS = 0.5
logger = logging.getLogger(__name__)
ERROR_PAGE_TITLE = re.compile(
    r"(?:error|(?:\d{3}\s*[-:]?\s*)?(?:internal server error|service unavailable|"
    r"bad gateway|gateway timeout|access denied|forbidden|not found)|오류|에러)",
    re.IGNORECASE,
)
TITLE_SELECTORS = ("h1", ".board-view-title", ".view-title", ".title")
CONTENT_SELECTORS = ("article", "main", ".board-view-content", ".view-content", ".content")
DATE_SELECTORS = ("time", "[datetime]", ".date", ".write-date", ".view-date")
ATTACHMENT_EXTENSIONS = ("pdf", "hwp", "hwpx", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "zip")
DATE_PATTERN = re.compile(r"(20\d{2})[.\-/년]\s*(\d{1,2})[.\-/월]\s*(\d{1,2})")


class InvalidCollectionPage(ValueError):
    """A temporary error or empty response must not become a stored document."""


# Playwright Chromium을 사용해 여러 모니터링 소스를 순서대로 수집
class PlaywrightCollector:

    # 브라우저를 실행하고 전달받은 모든 소스를 순서대로 처리
    async def collect_sources(
        self,
        sources: list[MonitoringSourceRequest],
    ) -> list[SourceCollectionResult]:
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(headless=True)
            try:
                return [await self._collect_source(browser, source) for source in sources]
            finally:
                await browser.close()

    # 기관 게시판 하나의 목록에서 상세 URL을 찾고 게시글을 수집
    # 실패 시 전체 작업을 중단하지 않고 소스별 실패 결과를 반환
    async def _collect_source(
        self,
        browser: Browser,
        source: MonitoringSourceRequest,
    ) -> SourceCollectionResult:
        page = await browser.new_page()
        page.set_default_timeout(PAGE_TIMEOUT_MS)
        try:
            if is_direct_document_url(source.list_url):
                document = await self._collect_document(page, source.list_url)
                return SourceCollectionResult(source_id=source.source_id, documents=[document])
            targets, reason = await self._list_targets(page, source)
            documents = []
            for url, published_at in targets.items():
                try:
                    documents.append(await self._collect_document(page, url, published_at))
                except (Error, OSError, ValueError) as exc:
                    if len(targets) == 1:
                        raise
                    reason = "DETAIL_ERROR"
                    logger.warning("상세 수집 실패 source_id=%s error=%s",
                                   source.source_id, type(exc).__name__)
            if targets and not documents:
                raise InvalidCollectionPage("선택한 게시글의 상세 내용을 읽지 못했습니다.")
            shortfall = None
            if len(documents) < source.detail_fetch_count:
                shortfall = CollectionShortfall(
                    requested_count=source.detail_fetch_count, reason=reason,
                )
            return SourceCollectionResult(
                source_id=source.source_id, documents=documents, shortfall=shortfall,
            )
        except (Error, OSError, ValueError) as exception:
            return SourceCollectionResult(
                source_id=source.source_id,
                error_message=str(exception)[:2000],
            )
        finally:
            await page.close()

    async def _list_targets(
        self, page: Page, source: MonitoringSourceRequest,
    ) -> tuple[dict[str, datetime | None], str]:
        profile = get_site_profile(source.list_url)
        current = source.list_url
        fingerprints = set()
        seen = set()
        targets = {}
        await self._load_page(page, current)
        for page_number in range(1, MAX_LIST_PAGES + 1):
            try:
                if profile.list_ready_selector:
                    await page.wait_for_selector(profile.list_ready_selector, state="attached")
                urls, dates = await self._list_links(page, source, profile)
                ids = [extract_external_document_id(url) or url for url in urls]
                fingerprint = frozenset(ids)
                if fingerprint in fingerprints:
                    return targets, "REPEATED_PAGE"
                fingerprints.add(fingerprint)
                for key, url in zip(ids, urls, strict=True):
                    if key in seen:
                        continue
                    seen.add(key)
                    targets[url] = dates.get(url)
                    if len(targets) == source.detail_fetch_count:
                        return targets, "COMPLETE"

                controls = await page.evaluate("""() => Array.from(
                    document.querySelectorAll("a[href], a[onclick], button[onclick]"),
                    el => ({href: el.getAttribute('href'), onclick: el.getAttribute('onclick')})
                )""")
                following = next_page_url(current, controls)
                if not following and not profile.dynamic_pager_selector:
                    return targets, "NO_MORE_PAGES"
                if page_number == MAX_LIST_PAGES:
                    return targets, "PAGE_LIMIT"
                if following:
                    current = following
                    await self._load_page(page, current)
                elif not await self._next_dynamic_page(page, profile, page_number + 1):
                    return targets, "NO_MORE_PAGES"
            except (Error, OSError, ValueError) as exc:
                if not targets:
                    raise
                logger.warning("목록 추가 탐색 실패 source_id=%s error=%s",
                               source.source_id, type(exc).__name__)
                return targets, "PAGE_ERROR"
        return targets, "PAGE_LIMIT"

    async def _next_dynamic_page(self, page: Page, profile: SiteProfile, number: int) -> bool:
        if not profile.dynamic_pager_selector or not profile.list_ready_selector:
            return False
        # Some boards replace the list without changing the URL. Only use a numbered
        # control inside the configured pager, and wait for actual document links to change.
        control = page.locator(profile.dynamic_pager_selector).filter(
            has_text=re.compile(rf"^\s*{number}\s*$")
        ).first
        if not await control.count():
            return False
        rows = page.locator(profile.list_ready_selector)
        before = await rows.evaluate_all("rows => rows.map(row => row.href)")
        await control.click()
        await page.wait_for_function(
            """([selector, before]) => {
                const links = Array.from(document.querySelectorAll(selector), row => row.href);
                return links.length && JSON.stringify(links) !== JSON.stringify(before);
            }""",
            arg=[profile.list_ready_selector, before], timeout=PAGE_TIMEOUT_MS,
        )
        return True

    async def _list_links(
        self, page: Page, source: MonitoringSourceRequest, list_profile: SiteProfile,
    ) -> tuple[list[str], dict[str, datetime]]:
        links = json.loads(await page.evaluate(
            """options => JSON.stringify(Array.from(
                document.querySelectorAll(options.linkSelector)
            ).map(element => ({
                href: element.getAttribute('href'),
                onclick: element.getAttribute('onclick'),
                rowText: (
                    (options.dateSelector
                        ? element.closest('tr, .toggle')
                            ?.querySelector(options.dateSelector)?.textContent
                        : element.closest('tr, .toggle')?.textContent) || ''
                ).trim()
            })))""",
            {
                "linkSelector": list_profile.list_link_selector,
                "dateSelector": list_profile.list_date_selector,
            },
        ))
        hrefs = []
        list_dates: dict[str, datetime] = {}
        for link in links:
            target = resolve_link_target(
                link["href"],
                link["onclick"],
                source.list_url,
            )
            if target:
                target = stable_detail_url(urljoin(source.list_url, target))
                if is_list_page(target, source.list_url):
                    continue
            hrefs.append(target)
            row_date = _parse_datetime(link["rowText"])
            if target and row_date:
                list_dates[target] = row_date
        # Include all rows on this page: pinned posts may already have appeared earlier.
        urls = select_document_urls(
            hrefs, source.list_url, source.url_include_pattern, len(hrefs),
        )
        return urls, list_dates

    async def _collect_document(
        self,
        page: Page,
        url: str,
        fallback_published_at: datetime | None = None,
    ) -> CollectedDocument:
        document = await self._load_page(
            page, url, extract_document=True, fallback_published_at=fallback_published_at,
        )
        assert document is not None
        return document

    async def _load_page(
        self,
        page: Page,
        url: str,
        *,
        extract_document: bool = False,
        fallback_published_at: datetime | None = None,
    ) -> CollectedDocument | None:
        for attempt in range(1, PAGE_ATTEMPTS + 1):
            try:
                response = await page.goto(
                    url, wait_until="domcontentloaded", timeout=PAGE_TIMEOUT_MS,
                )
                if response is not None and response.status >= 400:
                    message = f"수집 페이지 HTTP 오류: {response.status}"
                    if response.status in {408, 425, 429} or response.status >= 500:
                        raise InvalidCollectionPage(message)
                    raise ValueError(message)
                if ERROR_PAGE_TITLE.fullmatch((await page.title()).strip()):
                    raise InvalidCollectionPage(
                        "사이트가 정상 게시글 대신 오류 페이지를 반환했습니다.",
                    )
                if extract_document:
                    return await self._extract_document(page, url, fallback_published_at)
                return None
            except (InvalidCollectionPage, PlaywrightTimeoutError) as exception:
                logger.warning(
                    "Collection page unavailable url=%s attempt=%s/%s reason=%s",
                    url, attempt, PAGE_ATTEMPTS,
                    str(exception) if isinstance(exception, InvalidCollectionPage)
                    else "navigation_timeout",
                )
                if attempt == PAGE_ATTEMPTS:
                    raise
                await asyncio.sleep(PAGE_RETRY_DELAY_SECONDS)
        return None

    async def _extract_document(
        self,
        page: Page,
        url: str,
        fallback_published_at: datetime | None = None,
    ) -> CollectedDocument:
        profile = get_site_profile(url)
        title = await _first_text(page, profile.title_selectors)
        if not title and profile != DEFAULT_PROFILE:
            title = await _first_text(page, TITLE_SELECTORS)
        if not title:
            title = (await page.title()).strip()
            if ERROR_PAGE_TITLE.fullmatch(title):
                raise InvalidCollectionPage("사이트가 정상 게시글 대신 오류 페이지를 반환했습니다.")
        if not title:
            raise InvalidCollectionPage(f"게시글 제목을 찾을 수 없습니다: {url}")

        content_text = None
        if profile.content_html_selector:
            content_text = await _html_field_text(page, profile.content_html_selector)
        if not content_text:
            content_text = await _first_text(page, profile.content_selectors)

        attachments = await _collect_attachments(page, url)
        if not content_text and profile != DEFAULT_PROFILE:
            selector = profile.body_image_selector or ", ".join(
                f"{container} img[src]" for container in profile.content_selectors
            )
            originals = {file.download_url for file in attachments}
            for image in await _body_images(page, url, selector):
                if image.download_url not in originals:
                    attachments.append(image)
        if not content_text and not attachments:
            raise InvalidCollectionPage("게시글 본문과 첨부파일을 모두 찾을 수 없습니다.")

        return CollectedDocument(
            original_url=url,
            external_document_id=extract_external_document_id(url),
            title=title,
            content_text=content_text,
            published_at=(
                _parse_datetime(await _first_date_value(page, profile.date_selectors))
                or fallback_published_at
            ),
            attachments=attachments,
        )


async def _first_text(page: Page, selectors: tuple[str, ...]) -> str | None:
    for selector in selectors:
        locator = page.locator(selector).first
        if await locator.count() == 0:
            continue
        normalized = " ".join((await locator.inner_text()).split())
        if normalized:
            return normalized
    return None


async def _html_field_text(page: Page, selector: str) -> str | None:
    locator = page.locator(selector).first
    if await locator.count() == 0:
        return None
    # iframe 로딩을 기다리지 않고 textarea의 HTML 원본을 실행 없이 텍스트로 읽는다.
    text = await locator.evaluate("""element => {
        const doc = new DOMParser().parseFromString(element.value, 'text/html');
        doc.querySelectorAll('script, style, noscript').forEach(node => node.remove());
        doc.querySelectorAll('br').forEach(node => node.replaceWith(' '));
        doc.querySelectorAll('p, div, li, tr, td, th, h1, h2, h3, h4, h5, h6')
            .forEach(node => node.append(' '));
        return doc.body.textContent || '';
    }""")
    return " ".join(text.split()) or None


async def _first_date_value(
    page: Page,
    selectors: tuple[str, ...] = DATE_SELECTORS,
) -> str | None:
    for selector in selectors:
        locator = page.locator(selector).first
        if await locator.count() == 0:
            continue
        value = await locator.get_attribute("datetime") or await locator.inner_text()
        if value and value.strip():
            return value.strip()
    return None


def _parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        pass

    match = DATE_PATTERN.search(value)
    if match:
        return datetime(*(int(part) for part in match.groups()))

    for date_format in ("%b %d, %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(value, date_format)
        except ValueError:
            continue
    return None


async def _body_images(page: Page, page_url: str, selector: str) -> list[CollectedAttachment]:
    # The notice can consist of a poster alone. Keep its source, not a duplicate
    # of the title from the alt attribute. Broken images and icons are not notices.
    images = page.locator(selector)
    if not await images.count():
        return []
    # Hidden lazy images must not delay a valid notice or its ordinary attachments.
    try:
        await page.wait_for_function(
            """selector => [...document.querySelectorAll(selector)].every(img => {
                if (!img.getClientRects().length || img.complete) return true;
                if (img.loading === 'lazy') img.loading = 'eager';
                return false;
            })""",
            arg=selector, timeout=PAGE_TIMEOUT_MS,
        )
    except PlaywrightTimeoutError:
        pass  # Keep the images which have already loaded.
    sources = await images.evaluate_all(r"""images => images
        .filter(img => img.complete && img.naturalWidth >= 200 && img.naturalHeight >= 200
            && Math.max(img.naturalWidth, img.naturalHeight) >= 400
            && img.getClientRects().length && getComputedStyle(img).visibility !== 'hidden'
            && !img.closest('header,footer,nav,[aria-hidden="true"]')
            && img.getAttribute('role') !== 'presentation'
            && !/(?:^|[\W_])(logo|icon|spacer|avatar)(?:$|[\W_])|로고|아이콘/i.test(
                [img.alt, img.id, img.className, new URL(img.src).pathname].join(' ')))
        .map(img => img.currentSrc || img.src)""")
    original = urlparse(page_url)
    attachments = []
    for url in dict.fromkeys(sources):
        target = urlparse(url)
        if (target.scheme, target.netloc) != (original.scheme, original.netloc):
            continue
        extension = re.search(r"\.(jpe?g|png|webp|gif)$", target.path, re.IGNORECASE)
        if extension and len(url) <= 2000:
            attachments.append(CollectedAttachment(
                file_name=f"본문 이미지 {len(attachments) + 1}{extension[0].lower()}",
                download_url=url, is_body_image=True,
            ))
    return attachments


async def _collect_attachments(page: Page, page_url: str) -> list[CollectedAttachment]:
    links = json.loads(await page.evaluate(
        """nameSelector => JSON.stringify(Array.from(
            document.querySelectorAll('a[href]')
        ).map(element => ({
            href: element.getAttribute('href'),
            text: (element.textContent || '').trim(),
            download: element.getAttribute('download') || '',
            onclick: element.getAttribute('onclick'),
            relatedFileName: (
                (nameSelector
                    ? element.closest('li')?.querySelector(nameSelector)?.textContent
                    : element.closest('li')?.querySelector('a[class*="ico_file_"]')?.textContent
                ) || ''
            ).trim()
        })))""",
        get_site_profile(page_url).attachment_name_selector,
    ))
    attachments: list[CollectedAttachment] = []
    seen: set[str] = set()
    extensions = "|".join(ATTACHMENT_EXTENSIONS)
    extension_pattern = re.compile(rf"\.({extensions})(?:$|[?#])", re.IGNORECASE)
    file_name_pattern = re.compile(rf"\.({extensions})\b", re.IGNORECASE)

    for link in links:
        raw_href = link["href"]
        text = link["text"]
        related_file_name = link["relatedFileName"]
        url = resolve_download_url(raw_href, page_url, link["onclick"])
        is_file = bool(
            link["download"]
            or extension_pattern.search(raw_href or "")
            or file_name_pattern.search(text)
            or file_name_pattern.search(related_file_name)
        )
        if not url or url in seen or not is_file:
            continue
        file_name = (
            link["download"]
            or related_file_name
            or text
            or url.rsplit("/", maxsplit=1)[-1]
        )
        normalized_file_name = normalize_attachment_file_name(file_name)
        attachments.append(
            CollectedAttachment(file_name=normalized_file_name[:500], download_url=url)
        )
        seen.add(url)
    return attachments
