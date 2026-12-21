"""Verify monitoring preferences independently of company edits with mocked APIs."""
import asyncio
import json
import os
from pathlib import Path
from urllib.parse import urlparse

from playwright.async_api import async_playwright, expect

BASE = os.environ.get("ANALYSIS_SETTINGS_PREVIEW_URL", "http://127.0.0.1:4173")
RESOURCES = Path(__file__).resolve().parents[2] / "backend/src/main/resources"


async def check(browser, width):
    page = await browser.new_page(viewport={"width": width, "height": 970})
    await page.add_init_script("sessionStorage.setItem('govinsight.accessToken', 'browser-test-placeholder')")
    state = dict(revision=0, reanalysisEnabled=False)
    writes = []
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))

    async def mock_api(route):
        request = route.request
        path = urlparse(request.url).path
        if request.method != "GET":
            writes.append((path, request.method, request.post_data_json))
        if path == "/api/evaluation-settings/analysis":
            if request.method == "PUT":
                payload = request.post_data_json
                if payload["revision"] != state["revision"]:
                    await route.fulfill(status=409, json=dict(isSuccess=False, message="다른 관리자가 설정을 변경했습니다."))
                    return
                state.update(revision=state["revision"] + 1, reanalysisEnabled=payload["reanalysisEnabled"])
            data = state
        elif path == "/api/evaluation-settings":
            data = dict(revision=11, updatedAt=None,
                        data=json.loads((RESOURCES / "opportunity-settings-defaults.json").read_text(encoding="utf8")),
                        catalog=json.loads((RESOURCES / "opportunity-settings-catalog.json").read_text(encoding="utf8")))
        else:
            data = []
        await route.fulfill(json=dict(isSuccess=True, data=data))

    await page.route("https://**/*", lambda route: route.abort())
    await page.route("**/api/**", mock_api)
    await page.goto(BASE + "/settings")
    tab = page.get_by_role("button", name="분석 설정", exact=True)
    switch = page.get_by_role("switch", name="모니터링 시 AI 재분석")
    company = page.get_by_placeholder("회사명을 입력해 주세요")
    await company.fill("저장 전 회사명")
    await tab.click()
    await expect(switch).not_to_be_checked()
    await switch.click()
    await expect(switch).to_be_checked()
    await page.get_by_role("button", name="우리 회사 정보", exact=True).click()
    await expect(company).to_have_value("저장 전 회사명")
    await page.reload()
    await tab.click()
    await expect(switch).to_be_checked()
    await switch.click()
    await expect(switch).not_to_be_checked()
    assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")

    state.update(revision=3, reanalysisEnabled=True)
    await switch.click()
    await expect(switch).to_be_disabled()
    await page.get_by_role("button", name="다시 불러오기", exact=True).click()
    await expect(switch).to_be_checked()
    await expect(switch).to_be_enabled()
    assert writes == [
        ("/api/evaluation-settings/analysis", "PUT", dict(revision=i, reanalysisEnabled=value))
        for i, value in enumerate((True, False, True))
    ], writes
    assert not errors, errors
    await page.close()


async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        try:
            for width in (1440, 390):
                await check(browser, width)
                print(f"PASS {width}px: independent preference, persistence, conflict recovery")
        finally:
            await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
