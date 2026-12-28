"""Exercise the built UI entirely from disk with mocked document and draft APIs."""
import asyncio
import os
from pathlib import Path
from urllib.parse import urlsplit

from playwright.async_api import async_playwright, expect

DIST = Path(__file__).resolve().parents[1] / "dist"
NAMES = ["실증계획서.hwpx", "사업계획서.hwpx", "참여기업 신청서.hwp", "수정공고.pdf"]
FIELDS = ["실증 목표", "추진 일정", "검증 방법", "기대 효과", "성과 활용"]


def document():
    item = dict(detectionId=1, documentId=1, versionId=1, runId=1, organizationName="검증 기관",
                boardName="사업공고", title="제조 실증 사업", changeType="NEW_DOCUMENT",
                attachmentCount=4, importance="HIGH", opportunityScore=80, opportunityPriority="HIGH",
                lastCheckedAt="2026-09-23T10:00:00")
    strategy = dict(decision="CONDITIONAL_GO", decisionReason="실증",
                    recommendedProject="제조 실증", recommendedParticipation="공동 참여",
                    alternativeParticipation="기술 공급", capabilityMatches=[], criticalGaps=[],
                    stopCriteria=[])
    preparation = dict(meetingAgenda=[], submissionReviewNotes=[], eligibilityChecklist=[],
                       submissionDocuments=[], applicationDeadline=None, strategy=strategy)
    proposal = dict(sections=[], documentType="PROPOSAL_REQUEST", draftStatus="READY",
                    draftReason="제안 준비안", sourceAttachmentNames=[], templateSections=[],
                    draftSections=[], preparation=preparation, preparationSchemaVersion=18)
    analysis = dict(summary="제조 AI 실증 지원", keyPoints=["실증"], importance="HIGH",
                    reason="실증", eligibility="REVIEW_REQUIRED", favorableOrNot="NOT_APPLICABLE",
                    proposal=proposal, opportunity=None)
    return item, dict(**item, originalUrl="https://example.org/notice", analysis=analysis,
                      publishedAt="2026-09-23T09:00:00", attachments=[])


def paged(items):
    return dict(content=items, totalPages=1, totalElements=len(items), page=0, size=20,
                first=True, last=True)


async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch(channel=os.getenv("CHROME_CHANNEL") or None)
        page = await browser.new_page(viewport={"width": 1440, "height": 950})
        page.set_default_timeout(5500)
        errors, calls, drafts = [], [], []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        item, detail = document()
        release = asyncio.Event()

        async def respond(route):
            url = urlsplit(route.request.url)
            if url.hostname != "preview.invalid":
                return await route.abort()
            path = url.path
            if path == "/documents":
                return await route.fulfill(path=DIST / "index.html")
            if path.startswith("/assets/"):
                return await route.fulfill(path=DIST / "assets" / Path(path).name)
            if not path.startswith("/api/"):
                return await route.abort()
            if path == "/api/monitoring-runs":
                data = paged([dict(runId=1, requestedAt="2026-09-23T10:00:00", triggerType="MANUAL",
                                   status="COMPLETED", totalSourceCount=1, detectedDocumentCount=1,
                                   warningCount=0, reportTitle="보고서")])
            elif path == "/api/bookmarks/versions":
                data = []
            elif path == "/api/document-detections":
                data = paged([item])
            elif path == "/api/document-detections/1":
                data = detail
            elif path.endswith("/similar-notices"):
                data = dict(currentNotice={}, similarNotices=[])
            elif path.endswith("/proposal-sources"):
                data = [dict(attachmentId=i, partIndex=0, attachmentName=name, fileName=name,
                             available=True, reason="") for i, name in enumerate(NAMES, 1)]
            elif path.endswith("/proposal-drafts/state"):
                data = dict(drafts=drafts, running=[])
            elif path.endswith("/inspect"):
                payload = route.request.post_data_json
                index, refresh = payload["attachmentId"], payload["forceRefresh"]
                calls.append((index, refresh))
                if index == 3 and not refresh:
                    await release.wait()
                if index == 4 and not refresh:
                    data = dict(status="NOT_WRITABLE", sectionTitles=[], message="")
                elif index == 3 and not refresh:
                    data = dict(status="UNAVAILABLE", sectionTitles=[], message="실패")
                else:
                    if refresh:
                        await asyncio.sleep(.3)
                    data = dict(status="WRITABLE", sectionTitles=FIELDS, message="")
            elif path.endswith("/proposal-draft"):
                payload = route.request.post_data_json
                assert payload["attachmentId"] == 4
                assert payload["selectedTitles"] == FIELDS[1:]
                data = dict(status="COMPLETED", fileName=NAMES[3], message="", sections=[
                    dict(title=t, body="초안 본문", confirmationItems=[], sourceQuote=t,
                         selectionReason="작성 항목", companyEvidence=["기술 A"])
                    for t in payload["selectedTitles"]])
                drafts.append(dict(attachmentId=4, partIndex=0, attachmentName=NAMES[3],
                                   result=data, revision=0, lastOperationId=None, canRestorePrevious=False))
            elif path.endswith("/last-viewed"):
                data = None
            else:
                errors.append(path)
                return await route.abort()
            await route.fulfill(json=dict(isSuccess=True, data=data, message="OK"))

        await page.route("**/*", respond)
        await page.add_init_script("sessionStorage.setItem('govinsight.accessToken','preview')")
        await page.goto("https://preview.invalid/documents")
        await page.locator(".document-row").click()
        proposal = page.get_by_role("button", name="사업 제안", exact=True)
        await expect(proposal).to_be_visible()
        assert calls == []
        await proposal.click()
        await expect(page.get_by_role("heading", name="제안서 초안", exact=True)).to_be_visible()
        panel = page.locator(".proposal-writer")
        await expect(page.locator(".proposal-writer .draft-total")).to_have_text("작성 가능 2개")
        await expect(panel.locator(".draft-spinner")).to_have_count(1)
        await expect(panel.locator("#draft-more-files")).to_be_hidden()
        await panel.locator(".draft-disclosure").click()
        for width in (1440, 768, 390, 320):
            await page.set_viewport_size({"width": width, "height": 960})
            assert await panel.evaluate("el => el.scrollWidth <= el.clientWidth")
            if os.getenv("DRAFT_PREVIEW"):
                await panel.screenshot(path=DIST / f"proposal-{width}.png")
            offset = await panel.locator(".draft-expanded").evaluate(
                "el => el.querySelector('.draft-name').getBoundingClientRect().left - "
                "el.querySelector('input').getBoundingClientRect().left")
            assert abs(offset) < 1, (width, offset)
        release.set()
        await expect(panel.get_by_text("분석 실패", exact=False)).to_be_visible()
        await panel.locator(".draft-drawer .draft-retry").click()
        await expect(panel.locator(".draft-drawer .draft-spinner")).to_be_visible()
        await expect(panel.locator(".draft-drawer")).to_have_count(0)
        await expect(panel.locator(".draft-expanded")).to_contain_text(NAMES[3])
        await expect(page.locator(".proposal-writer .draft-total")).to_have_text("작성 가능 3개")
        await panel.locator(".draft-select").first.click()
        await expect(panel.locator(".draft-create")).to_contain_text("4개 항목")
        await panel.locator(".draft-create").click()
        await expect(panel.locator(".proposal-writer__section")).to_have_count(4)
        await expect(panel.locator(".proposal-writer__result")).to_contain_text("기술 A")
        await page.get_by_role("button", name="사업 요약", exact=True).click()
        await proposal.click()
        await expect(panel.locator(".proposal-writer__section")).to_have_count(4)
        assert sorted(calls) == [(1, False), (2, False), (3, False), (4, False), (4, True)]
        await panel.get_by_role("button", name="다시 작성", exact=True).click()
        feedback = panel.locator("#proposal-rewrite-feedback")
        await feedback.fill("실증 절차를 구체화해 주세요.")
        await page.get_by_role("button", name="공고 분석", exact=True).click()
        await expect(panel).to_be_hidden()
        await proposal.click()
        await expect(feedback).to_have_value("실증 절차를 구체화해 주세요.")
        await panel.locator(".draft-status .draft-retry").click()
        await expect(panel.locator(".draft-expanded")).to_contain_text(NAMES[2])
        await panel.locator(".draft-line").filter(has_text=NAMES[3]).click()
        await panel.get_by_role("button", name="다시 작성", exact=True).click()
        await expect(feedback).to_have_value("실증 절차를 구체화해 주세요.")
        assert not errors, errors
        await browser.close()
        print("proposal tab, retry, promotion, fields, saved evidence and four widths OK")


if __name__ == "__main__":
    asyncio.run(main())
