"""Check similar notices and legal evidence using mocked APIs on DOCUMENT_DETAIL_PREVIEW_URL."""
import asyncio
import os
import runpy
from pathlib import Path
from urllib.parse import urlparse

from playwright.async_api import async_playwright, expect

detail = runpy.run_path(str(Path(__file__).with_name("documentDetailRefresh.browser.py")))
EVIDENCE = "동일 과업에 대한 지원금을 다른 기관에서 중복 수령할 수 없습니다. " * 24
SUMMARY = "두 사업의 지원 과업이 겹치는지 확인하세요."


def comparison():
    side = dict(organizationName="검증 기관", purpose="기술 실증", supportScale="1억 원",
                applicationDeadline="12월 31일", eligibility="중소기업", requiredPartner="대학")
    notices = [
        dict(detectionId=i, title=f"비교 공고 {i}", originalUrl=f"https://example.org/{i}",
             comparison={**side, "organizationName": f"기관 {i}"})
        for i in (3, 4)
    ]
    notices[0]["legalReview"] = dict(
        disclaimer="신청 전 담당 기관에 확인하세요.",
        checks=[dict(type="DUPLICATE_SUPPORT", label="중복지원",
                     finding="현재 공고: 동일 과업 제한 유사 공고: 중복 수령 제한",
                     evidence=f"현재 공고: {EVIDENCE}유사 공고: 동일 비용 중복 청구 금지")],
    )
    return dict(currentNotice=side, similarNotices=notices)


class ComparisonHarness(detail["Harness"]):
    async def route(self, route):
        path = urlparse(route.request.url).path
        if path == "/api/document-detections/2/similar-notices" and route.request.method == "GET":
            data = comparison()
        elif path == "/api/document-detections/2/similar-notices/3/legal-review" and route.request.method == "POST":
            data = dict(status="COMPLETED", insights=[dict(type="DUPLICATE_SUPPORT", comparison="중복 제한",
                        implication=SUMMARY, verification="과업 범위 대조", evidenceIds=[])])
        else:
            return await super().route(route)
        await route.fulfill(json=dict(isSuccess=True, data=data, message="OK"))


async def check(browser, width):
    h = await ComparisonHarness(browser).start()
    page = h.page
    try:
        await page.set_viewport_size(dict(width=width, height=900))
        await h.open(2, analysis_tab=False)
        tab = page.get_by_role("button", name="유사 공고 비교 2")
        await tab.press("Enter")
        await expect(tab).to_be_focused()
        table = page.locator(".similar-comparison-table")
        await expect(table).to_contain_text("기관 3")
        await page.locator(".legal-review summary").press("Enter")
        sources = page.locator(".legal-review__sources")
        await expect(sources.locator("section").last).to_contain_text("동일 비용 중복 청구 금지")
        await sources.get_by_role("button", name="전체 보기").press("Enter")
        dialog = page.get_by_role("dialog", name="현재 공고 원문 근거")
        await expect(dialog.locator(".comparison-dialog__content")).to_have_text(EVIDENCE.strip())
        await page.keyboard.press("Escape")
        await expect(dialog).to_have_count(0)

        await page.get_by_role("button", name="주의사항 요약").click()
        await expect(page.get_by_text(SUMMARY)).to_be_visible()
        await page.get_by_role("combobox", name="비교할 공고").select_option("1")
        await expect(table).to_contain_text("기관 4")
        await expect(page.get_by_text(SUMMARY)).to_have_count(0)
        await expect(page.locator(".legal-review details")).to_have_count(5)
        await expect(page.locator(".legal-review blockquote")).to_have_count(0)
    finally:
        await h.close()


async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch(channel=os.environ.get("BROWSER_CHANNEL", "msedge"))
        try:
            for width in (1440, 390):
                await check(browser, width)
        finally:
            await browser.close()
    print("PASS: comparison selection, evidence dialog, keyboard, summary reset and missing review")


if __name__ == "__main__":
    asyncio.run(main())
