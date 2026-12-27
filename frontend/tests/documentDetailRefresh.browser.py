"""Verify document detail polling using only mocked GET APIs and an Edge virtual clock."""
import asyncio
import copy
import os
from collections import Counter, defaultdict, deque
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

from playwright.async_api import Error, async_playwright, expect

BASE = os.environ.get("DOCUMENT_DETAIL_PREVIEW_URL", "http://127.0.0.1:4197")
OUT = Path("frontend/dist/document-detail-refresh-checks")
WAITING = "AI 분석을 준비하고 있어요"
EMPTY = "분석 실패"
EMPTY_REASON = "분석을 완료하지 못했어요. 원문을 확인하거나 다시 모니터링해 주세요."
PROPOSAL_ENDED = "사업 제안 준비가 종료되었지만 결과를 저장하지 못했습니다. 원문을 확인하거나 다시 모니터링해 주세요."
ERROR_MESSAGE = "상세 조회 실패 검증"
SUMMARY = "새로 도착한 분석 결과입니다. 제조 AI 실증 과업을 검토합니다."
READY_TEXT = "자동 갱신으로 도착한 제안 본문입니다. 실증 범위를 협의합니다."


def row(identifier):
    return dict(runId=7, detectionId=identifier, documentId=identifier, versionId=identifier,
                organizationName="검증 기관", boardName="사업공고", title=f"상세 갱신 공고 {identifier}",
                changeType="NEW_DOCUMENT", attachmentCount=0, importance="NORMAL",
                opportunityScore=70, opportunityPriority="NORMAL", lastCheckedAt="2026-10-08T09:00:00")


def analysis(status="GENERATING", summary=SUMMARY):
    return dict(summary=summary, keyPoints=["실증 과업과 신청 조건을 확인합니다."], importance="NORMAL",
                reason="제조 AI 실증 관련 공고입니다.", eligibility="REVIEW_REQUIRED",
                favorableOrNot="NOT_APPLICABLE", opportunity=None, applicationDeadline=None,
                proposal=dict(documentType="PROPOSAL_REQUEST", draftStatus=status,
                    draftReason="제안을 준비하고 있습니다.", sourceAttachmentNames=[], templateSections=[],
                    preparation=None, preparationSchemaVersion=19,
                    sections=[dict(title="우리 회사와 연결되는 부분", body="제조 AI 역량을 검토합니다."),
                              dict(title="이 공고에서 중요하게 볼 점", body="필수 참여 조건을 확인합니다.")],
                    draftSections=[dict(title="수행 계획", body=READY_TEXT)] if status == "READY" else []))


def detail(identifier=1, pending=True, result=None):
    return dict(**row(identifier), originalUrl=f"https://example.org/notice/{identifier}",
                publishedAt="2026-10-08T09:00:00", analysisPending=pending,
                analysis=result, attachments=[])


def paged(items):
    return dict(content=items, totalPages=1, totalElements=len(items), page=0, size=20, first=True, last=True)


@dataclass
class Gate:
    started: asyncio.Event = field(default_factory=asyncio.Event)
    release: asyncio.Event = field(default_factory=asyncio.Event)
    finished: asyncio.Event = field(default_factory=asyncio.Event)


@dataclass
class Reply:
    data: dict | None = None
    status: int = 200
    gate: Gate | None = None


class Harness:
    def __init__(self, browser):
        self.browser = browser
        self.page = None
        self.states = {1: detail(), 2: detail(2, False, analysis("READY", "두 번째 공고의 분석입니다."))}
        self.list_rows = [row(1), row(2)]
        self.list_requests = 0
        self.replies = defaultdict(deque)
        self.counts = Counter()
        self.started = defaultdict(asyncio.Event)
        self.finished = defaultdict(asyncio.Event)
        self.gates = []
        self.errors = []
        self.unexpected = []

    async def start(self):
        self.page = await self.browser.new_page(viewport={"width": 1440, "height": 1000})
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))
        await self.page.add_init_script("""
          sessionStorage.setItem('govinsight.accessToken', 'browser-test-placeholder');
          window.__detailRequests = [];
          const originalFetch = window.fetch;
          window.fetch = (input, options) => {
            const url = typeof input === 'string' ? input : input.url;
            if (!/\\/api\\/document-detections\\/\\d+$/.test(url)) return originalFetch(input, options);
            const record = {url, active: true, aborted: false};
            window.__detailRequests.push(record);
            options?.signal?.addEventListener('abort', () => { record.aborted = true; });
            return originalFetch(input, options).then(response => {
              record.active = false; return response;
            }, error => { record.active = false; record.error = error.name; throw error; });
          };
        """)
        await self.page.clock.install(time="2026-10-08T00:00:00Z")
        await self.page.route("https://**/*", lambda route: route.abort())
        await self.page.route("**/api/**", self.route)
        await self.page.goto(BASE + "/documents")
        await expect(self.page.locator(".document-row")).to_have_count(2)
        await self.page.clock.pause_at("2026-10-08T00:01:00Z")
        return self

    async def route(self, route):
        path = urlparse(route.request.url).path
        if route.request.method != "GET":
            self.unexpected.append((route.request.method, path))
            await route.abort()
            return
        gate, identifier, count = None, None, None
        if path == "/api/monitoring-runs":
            data = paged([dict(runId=7, requestedAt="2026-10-08T09:00:00", status="COLLECTED",
                               triggerType="MANUAL", totalSourceCount=1, detectedDocumentCount=2, warningCount=0)])
        elif path == "/api/bookmarks/versions":
            data = []
        elif path == "/api/document-detections":
            self.list_requests += 1
            data = paged(self.list_rows)
        elif path in ("/api/document-detections/1", "/api/document-detections/2"):
            identifier = int(path.rsplit("/", 1)[1])
            self.counts[identifier] += 1
            count = self.counts[identifier]
            reply = self.replies[identifier].popleft() if self.replies[identifier] else Reply(self.states[identifier])
            data, gate = copy.deepcopy(reply.data), reply.gate
            self.started[identifier, count].set()
            if gate:
                self.gates.append(gate)
                gate.started.set()
                await gate.release.wait()
            try:
                await route.fulfill(status=reply.status, json=dict(isSuccess=reply.status == 200,
                                    data=data, message=ERROR_MESSAGE if reply.status != 200 else "OK"))
            except Error:
                if gate is None:
                    raise
            finally:
                self.finished[identifier, count].set()
                if gate:
                    gate.finished.set()
            return
        elif path.endswith("/similar-notices"):
            data = dict(currentNotice={}, similarNotices=[])
        elif path.endswith("/proposal-sources") or path.endswith("/proposal-drafts"):
            data = []
        elif path.endswith("/proposal-drafts/state"):
            data = dict(drafts=[], running=[])
        else:
            self.unexpected.append((route.request.method, path))
            await route.abort()
            return
        await route.fulfill(json=dict(isSuccess=True, data=data, message="OK"))

    async def open(self, identifier=1, analysis_tab=True):
        await self.page.locator(".document-row").filter(has_text=f"상세 갱신 공고 {identifier}").click()
        await self.wait_request(identifier, 1)
        if analysis_tab:
            await self.page.get_by_role("button", name="공고 분석", exact=True).click()

    async def wait_request(self, identifier, count):
        await asyncio.wait_for(self.started[identifier, count].wait(), 5)

    async def tick(self, identifier=1):
        expected = self.counts[identifier] + 1
        await self.page.clock.run_for(3001)
        await self.wait_request(identifier, expected)

    async def stopped(self, identifier=1):
        before = self.counts[identifier]
        await self.page.clock.run_for(12001)
        assert self.counts[identifier] == before, (before, self.counts)

    async def close(self):
        for gate in self.gates:
            gate.release.set()
        await self.page.close()
        assert not self.errors, self.errors
        assert not self.unexpected, self.unexpected


async def manual_proposal(browser, score):
    h = await Harness(browser).start()
    gate = Gate()
    calls = []

    async def prepare(route):
        calls.append(route.request.method)
        gate.started.set()
        await gate.release.wait()
        if len(calls) == 1:
            await route.fulfill(status=502, json=dict(isSuccess=False, message="제안 생성에 실패했습니다."))
            return
        result["proposal"].update(draftStatus="STRATEGY_READY", preparation=dict(
            meetingAgenda=[], submissionDocuments=[], eligibilityChecklist=[],
            strategy=dict(decision="HOLD", decisionReason="직접 신청 대신 공급 조건을 확인합니다.",
                          recommendedProject="공정 실증 협의", capabilityMatches=[], criticalGaps=[],
                          stopCriteria=[])))
        await route.fulfill(json=dict(isSuccess=True, data=True))

    try:
        result = analysis("NOT_RECOMMENDED")
        result.update(eligibility="INELIGIBLE", opportunity=dict(score=80, priority="NORMAL",
            dimensions=[dict(type="COMPANY_FIT", score=score, reason="기술이 일부 연결됩니다.")]))
        h.states[1] = detail(pending=False, result=result)
        await h.page.route("**/api/document-detections/1/proposal-prepare", prepare)
        await h.page.set_viewport_size({"width": 390, "height": 980})
        await h.open(analysis_tab=False)
        await h.page.get_by_role("button", name="사업 제안", exact=True).click()
        button = h.page.get_by_role("button", name="사업 제안 생성", exact=True)
        writer = await h.page.locator(".proposal-writer").element_handle()
        await expect(h.page.locator(".proposal-writer__empty")).to_have_text("수집된 첨부파일이 없습니다.")
        assert not calls
        notice = h.page.locator(".brief-fit-notice")
        if score >= 60:
            await expect(notice).to_have_count(0)
            await expect(h.page.locator(".brief-preview")).to_contain_text("제조 AI 역량")
            await expect(button).to_have_count(0)
            return
        await expect(notice.locator("svg")).to_be_visible()
        await expect(h.page.locator(".brief-preview, .proposal-draft-panel")).to_have_count(0)
        await expect(h.page.get_by_text("우리 회사가 검토할 내용", exact=True)).to_have_count(0)
        await expect(h.page.locator(".brief-fit-notice + .proposal-writer")).to_be_visible()
        if score in (39, 40):
            name = "proposal-notice" if score == 39 else "proposal-manual"
            for width in (320, 390, 768, 1440):
                await h.page.set_viewport_size({"width": width, "height": 980})
                assert await notice.evaluate("el => el.scrollWidth <= el.clientWidth")
                await notice.screenshot(path=str(OUT / f"{name}-{width}.png"))
        if score < 40:
            await expect(notice).to_contain_text("이 공고는 사업 제안을 생성하지 않습니다")
            await expect(notice).to_contain_text("40점 미만")
            await expect(button).to_have_count(0)
            return
        await expect(notice).to_contain_text(f"적합도는 {score}점입니다")
        await expect(notice.get_by_role("button", name="사업 제안 생성", exact=True)).to_be_visible()
        await button.click()
        await asyncio.wait_for(gate.started.wait(), 4)
        await expect(h.page.locator(".brief-progress")).to_be_visible()
        await expect(h.page.locator(".brief-preview, .brief-fit-notice")).to_have_count(0)
        await expect(button).to_have_count(0)
        assert await h.page.locator(".drawer--detail").evaluate("el => el.scrollWidth <= el.clientWidth")
        gate.release.set()
        await expect(notice.get_by_role("alert")).to_contain_text("실패")
        await button.click()
        strategy = h.page.locator("#proposal-strategy")
        await expect(strategy).to_contain_text("직접 신청 대신 공급 조건")
        await expect(notice).to_have_count(0)
        await expect(strategy.locator("header .badge")).to_have_text("AI 제안")
        await expect(h.page.locator(".brief-progress")).to_have_count(0)
        await expect(h.page.locator(".proposal-preparation + .proposal-writer h3")).to_have_text("제안서 초안")
        assert await writer.evaluate("el => el.isConnected")
        await expect(h.page.locator(".detail-tabs button.active")).to_have_text("사업 제안")
        assert calls == ["POST", "POST"]
    finally:
        gate.release.set()
        await h.close()


async def waiting_to_ready(browser):
    h = await Harness(browser).start()
    try:
        await h.open()
        await expect(h.page.get_by_text(WAITING, exact=True)).to_be_visible()
        await h.page.get_by_role("button", name="사업 제안", exact=True).click()
        await expect(h.page.locator(".brief-progress svg")).to_be_visible()
        await expect(h.page.locator(".proposal-writer")).to_be_visible()
        h.states[1] = detail(result=analysis())
        await h.tick()
        await expect(h.page.locator(".brief-preview")).to_be_visible()
        await h.page.get_by_role("button", name="공고 분석", exact=True).click()
        await expect(h.page.locator(".summary-text")).to_have_text(SUMMARY)
        await h.page.get_by_role("button", name="사업 제안", exact=True).click()
        await expect(h.page.locator(".brief-progress svg")).to_have_css("animation-name", "brief-spin")
        await expect(h.page.locator(".brief-progress")).to_have_text("")
        await expect(h.page.locator(".brief-preview")).to_contain_text("제조 AI 역량을 검토합니다.")
        await expect(h.page.locator(".brief-progress")).to_be_visible()
        OUT.mkdir(parents=True, exist_ok=True)
        await h.page.locator(".brief-preview").screenshot(path=str(OUT / "proposal-loading.png"))
        h.states[1] = detail(pending=False, result=analysis("READY"))
        await h.tick()
        await expect(h.page.locator(".proposal-draft-panel")).to_contain_text(READY_TEXT)
        await expect(h.page.locator(".detail-tabs button.active")).to_have_text("사업 제안")
        await h.stopped()
        for width in (1440, 390):
            await h.page.set_viewport_size({"width": width, "height": 1000})
            assert await h.page.locator(".drawer--detail").evaluate("el => el.scrollWidth <= el.clientWidth")
            OUT.mkdir(parents=True, exist_ok=True)
            await h.page.screenshot(path=str(OUT / f"ready-{width}.png"))
    finally:
        await h.close()


async def terminal_without_result(browser, had_analysis):
    h = await Harness(browser).start()
    try:
        if had_analysis:
            h.states[1] = detail(result=analysis())
        await h.open()
        if had_analysis:
            await expect(h.page.locator(".summary-text")).to_have_text(SUMMARY)
            await h.page.get_by_role("button", name="사업 제안", exact=True).click()
        else:
            await expect(h.page.get_by_text(WAITING, exact=True)).to_be_visible()
        h.states[1]["analysisPending"] = False
        await h.tick()
        if had_analysis:
            await expect(h.page.locator(".proposal-draft-panel")).to_contain_text(PROPOSAL_ENDED)
        else:
            await expect(h.page.get_by_text(EMPTY, exact=True)).to_be_visible()
            await expect(h.page.get_by_text(EMPTY_REASON, exact=True)).to_be_visible()
            await expect(h.page.get_by_text(WAITING, exact=True)).to_have_count(0)
        await h.stopped()
    finally:
        await h.close()


async def initial_terminal(browser):
    h = await Harness(browser).start()
    try:
        h.states[1] = detail(pending=False)
        await h.open()
        await expect(h.page.get_by_text(EMPTY, exact=True)).to_be_visible()
        await h.stopped()
    finally:
        await h.close()


async def retry_errors(browser):
    h = await Harness(browser).start()
    try:
        h.replies[1].append(Reply(status=500))
        await h.open(analysis_tab=False)
        await expect(h.page.get_by_text(ERROR_MESSAGE, exact=True)).to_be_visible()
        await expect(h.page.get_by_role("button", name="다시 불러오기", exact=True)).to_be_visible()
        await h.tick()
        await h.page.get_by_role("button", name="공고 분석", exact=True).click()
        await expect(h.page.get_by_text(WAITING, exact=True)).to_be_visible()
        await h.page.get_by_role("button", name="사업 제안", exact=True).click()
        await expect(h.page.locator(".brief-progress svg")).to_be_visible()
        await expect(h.page.locator(".proposal-writer")).to_be_visible()
        h.states[1] = detail(result=analysis())
        await h.tick()
        await expect(h.page.locator(".brief-preview")).to_be_visible()
        await h.page.get_by_role("button", name="공고 분석", exact=True).click()
        await expect(h.page.locator(".summary-text")).to_have_text(SUMMARY)
        h.replies[1].append(Reply(status=503))
        await h.tick()
        await expect(h.page.get_by_text(ERROR_MESSAGE, exact=True)).to_be_visible()
        await expect(h.page.locator(".summary-text")).to_have_text(SUMMARY)
        h.states[1] = detail(pending=False, result=analysis("READY", "오류 후 복구된 분석입니다."))
        await h.tick()
        await expect(h.page.locator(".summary-text")).to_have_text("오류 후 복구된 분석입니다.")
        await expect(h.page.get_by_text(ERROR_MESSAGE, exact=True)).to_have_count(0)
        await h.stopped()
    finally:
        await h.close()


async def client_error_requires_manual_retry(browser):
    h = await Harness(browser).start()
    try:
        h.replies[1].append(Reply(status=404))
        await h.open(analysis_tab=False)
        await expect(h.page.get_by_text(ERROR_MESSAGE, exact=True)).to_be_visible()
        await h.stopped()
        h.states[1] = detail(pending=False, result=analysis("READY"))
        await h.page.get_by_role("button", name="다시 불러오기", exact=True).click()
        await h.wait_request(1, 2)
        await h.page.get_by_role("button", name="공고 분석", exact=True).click()
        await expect(h.page.locator(".summary-text")).to_have_text(SUMMARY)
        await h.stopped()
    finally:
        await h.close()


async def slow_poll_is_singleflight_and_times_out(browser):
    h = await Harness(browser).start()
    try:
        await h.open()
        await expect(h.page.get_by_text(WAITING, exact=True)).to_be_visible()
        gate = Gate()
        h.replies[1].append(Reply(detail(result=analysis(summary="시간 초과된 오래된 결과")), gate=gate))
        await h.tick()
        await asyncio.wait_for(gate.started.wait(), 5)
        count = h.counts[1]
        await h.page.clock.run_for(9000)
        assert h.counts[1] == count, "A second request started while the current request was in flight"
        await h.page.clock.run_for(1001)
        await expect(h.page.get_by_role("button", name="다시 불러오기", exact=True)).to_be_visible()
        assert await h.page.evaluate("window.__detailRequests.at(-1).aborted")
        h.states[1] = detail(pending=False, result=analysis("READY", "시간 초과 후 최신 결과"))
        gate.release.set()
        await asyncio.wait_for(gate.finished.wait(), 5)
        await h.tick()
        await expect(h.page.locator(".summary-text")).to_have_text("시간 초과 후 최신 결과")
        await expect(h.page.get_by_text("시간 초과된 오래된 결과", exact=True)).to_have_count(0)
        await h.stopped()
    finally:
        await h.close()


async def hidden_tab_pauses_and_resumes(browser):
    h = await Harness(browser).start()
    try:
        await h.open()
        await expect(h.page.get_by_text(WAITING, exact=True)).to_be_visible()
        await h.page.evaluate("""() => {
          Object.defineProperty(document, 'visibilityState', {configurable: true, get: () => 'hidden'});
          Object.defineProperty(document, 'hidden', {configurable: true, get: () => true});
          document.dispatchEvent(new Event('visibilitychange'));
        }""")
        before = h.counts[1]
        await h.page.clock.run_for(12001)
        assert h.counts[1] == before
        h.states[1] = detail(pending=False, result=analysis("READY"))
        await h.page.evaluate("""() => {
          Object.defineProperty(document, 'visibilityState', {configurable: true, get: () => 'visible'});
          Object.defineProperty(document, 'hidden', {configurable: true, get: () => false});
          document.dispatchEvent(new Event('visibilitychange'));
        }""")
        await h.wait_request(1, before + 1)
        await expect(h.page.locator(".summary-text")).to_have_text(SUMMARY)
        await h.stopped()
    finally:
        await h.close()


async def closing_or_switching_ignores_late_response(browser, switch):
    h = await Harness(browser).start()
    try:
        await h.open()
        await expect(h.page.get_by_text(WAITING, exact=True)).to_be_visible()
        gate = Gate()
        h.replies[1].append(Reply(detail(pending=False, result=analysis("READY", "이전 공고의 늦은 결과")), gate=gate))
        await h.tick()
        await asyncio.wait_for(gate.started.wait(), 5)
        if switch:
            # Exercise the existing drawer's detectionId change without accessing React internals.
            await h.page.locator(".document-row").filter(has_text="상세 갱신 공고 2").evaluate("el => el.click()")
            await h.wait_request(2, 1)
            await expect(h.page.locator(".document-detail h2")).to_have_text("상세 갱신 공고 2")
            await h.page.get_by_role("button", name="공고 분석", exact=True).click()
            await expect(h.page.locator(".summary-text")).to_have_text("두 번째 공고의 분석입니다.")
        else:
            await h.page.get_by_role("button", name="목록으로", exact=True).click()
            await expect(h.page.locator(".drawer--detail")).to_have_count(0)
        assert await h.page.evaluate("window.__detailRequests.filter(r => r.url.endsWith('/1')).at(-1).aborted")
        gate.release.set()
        await asyncio.wait_for(gate.finished.wait(), 5)
        await h.stopped()
        await expect(h.page.get_by_text("이전 공고의 늦은 결과", exact=True)).to_have_count(0)
        if switch:
            await expect(h.page.locator(".summary-text")).to_have_text("두 번째 공고의 분석입니다.")
            await h.stopped(2)
        else:
            await expect(h.page.locator(".drawer--detail")).to_have_count(0)
    finally:
        await h.close()


async def failure_labels_and_readable_reason(browser, width):
    h = Harness(browser)
    h.list_rows = [dict(row(1), opportunityScore=None, opportunityPriority=None, analysisStatus="FAILED"),
                   dict(row(2), opportunityScore=None, opportunityPriority=None, analysisStatus="PENDING")]
    reason = "본문·첨부파일에서 읽을 텍스트를 찾지 못했어요. 이미지로 된 공고일 수 있으니 원문을 확인해 주세요."
    h.states[1] = dict(detail(pending=False), analysisStatus="FAILED", analysisFailureReason=reason)
    h.states[2] = dict(detail(2), analysisStatus="PENDING", analysisFailureReason=None)
    await h.start()
    try:
        await h.page.set_viewport_size({"width": width, "height": 900})
        rows = h.page.locator(".document-row")
        await expect(rows.nth(0).locator(".badge--danger")).to_have_text("분석 실패")
        await expect(rows.nth(1).locator(".document-row__importance")).to_have_text("분석 중")
        await h.open(analysis_tab=False)
        notice = h.page.locator(".business-summary__status--failed")
        await expect(notice).to_contain_text(reason)
        await expect(notice.get_by_role("link", name="원문 확인")).to_have_count(0)
        await expect(h.page.get_by_role("link", name="원문 보기", exact=True)).to_have_attribute("href", h.states[1]["originalUrl"])
        await h.page.get_by_role("button", name="공고 분석", exact=True).click()
        panel = h.page.locator(".analysis-failure")
        await expect(panel).to_contain_text(reason)
        await expect(panel.get_by_role("link", name="원문 확인")).to_have_count(0)
        await expect(h.page.locator(".attachments-empty")).to_contain_text("등록된 첨부파일이 없어요.")
        await expect(h.page.locator(".attachments .badge")).to_have_count(0)
        await h.stopped()
        assert await h.page.locator(".drawer--detail").evaluate("e => e.scrollWidth <= e.clientWidth"), "detail overflow"
        OUT.mkdir(parents=True, exist_ok=True)
        await h.page.screenshot(path=str(OUT / f"analysis-failure-{width}.png"))
        h.states[1]["attachments"] = [dict(fileName="공고문.pdf", fileExtension="pdf", fileSize=1024,
                                          parseStatus="COMPLETED", downloadUrl="https://example.org/file.pdf")]
        await h.page.get_by_role("button", name="목록으로", exact=True).click()
        await expect(rows).to_have_count(2)
        await h.open()
        await expect(h.page.locator(".attachments-empty")).to_have_count(0)
        await expect(h.page.locator(".attachments .badge")).to_have_text("1개")
        await expect(h.page.locator(".attachment-row")).to_contain_text("공고문.pdf")
        await expect(h.page.locator(".attachment-row")).to_have_attribute("href", "https://example.org/file.pdf")
        await h.page.get_by_role("button", name="목록으로", exact=True).click()
        await expect(rows).to_have_count(2)
        await h.open(2)
        await expect(h.page.get_by_text(WAITING, exact=True)).to_be_visible()
        h.states[2] = dict(detail(2, pending=False), analysisStatus="FAILED", analysisFailureReason=EMPTY_REASON)
        h.list_rows[1]["analysisStatus"] = "FAILED"
        await h.tick(2)
        await expect(h.page.locator(".analysis-failure")).to_contain_text(EMPTY_REASON)
        await h.stopped(2)
        await h.page.get_by_role("button", name="목록으로", exact=True).click()
        await expect(rows.nth(1).locator(".badge--danger")).to_have_text("분석 실패")
    finally:
        await h.close()


async def list_refreshes_until_analysis_finishes(browser):
    h = Harness(browser)
    h.list_rows[0].update(analysisStatus="PENDING", opportunityScore=None, opportunityPriority=None)
    await h.start()
    try:
        row_badge = h.page.locator(".document-row").first.locator(".document-row__importance")
        await expect(row_badge).to_have_text("분석 중")
        before = h.list_requests
        await h.page.evaluate("Object.defineProperty(document, 'hidden', { configurable: true, value: true })")
        await h.page.clock.run_for(10001)
        assert h.list_requests == before
        await h.page.evaluate("Object.defineProperty(document, 'hidden', { configurable: true, value: false })")
        h.list_rows[0]["analysisStatus"] = "FAILED"
        await h.page.clock.run_for(5001)
        await expect(row_badge).to_have_text("분석 실패")
        before = h.list_requests
        await h.page.clock.run_for(15001)
        assert h.list_requests == before, "terminal list must stop polling"
    finally:
        await h.close()


async def legacy_company_wording(browser, width):
    h = Harness(browser)
    result = analysis("READY", "회사 프로필에는 지원 이력이 없습니다.")
    connections = [
        "이번 공고의 반도체 분야는 우리 회사의 제조 데이터 분석 경험과 연결됩니다.",
        "OEE 시스템에서 로그 분석을 자동화했습니다. 이 경험은 설비 가동 분석 역량을 보여줍니다.",
        "진행 중인 예지보전 과제의 성능은 아직 검증되지 않았습니다.",
        "사업화 평가에서 현장 구축 경험은 강점입니다. 반복 판매 실적은 별도 근거가 필요합니다.",
    ]
    result["proposal"]["sections"][0]["body"] = "\n\n".join(connections)
    result["proposal"]["sections"][1]["body"] = (
        "회사 프로필에는 해당 1단계 지원 이력이 없어 현재 회사 정보에서 확인되지 않습니다.\n\n"
        "사업자등록 정보와 기업부설연구소 인정서를 확인합니다."
    )
    h.states[1] = detail(pending=False, result=result)
    await h.start()
    try:
        await h.page.set_viewport_size({"width": width, "height": 1000})
        await h.open()
        await expect(h.page.locator(".summary-text")).to_have_text("우리 회사 정보에는 지원 이력이 없습니다.")
        company_card = h.page.locator(".notice-insights .proposal-step").first
        await expect(company_card.locator("h4")).to_have_text("우리 회사와 연결되는 부분")
        await expect(company_card.locator("p")).to_have_text(connections)
        gaps = await company_card.locator("p").evaluate_all(
            "ps => ps.slice(1).map((p, i) => p.getBoundingClientRect().top - ps[i].getBoundingClientRect().bottom)"
        )
        assert gaps == [4] * (len(connections) - 1)
        assert await company_card.evaluate("el => el.scrollWidth <= el.clientWidth")
        paragraphs = h.page.locator(".notice-insights .proposal-step").nth(1).locator("p")
        await expect(paragraphs).to_have_text([
            "우리 회사 정보에서 해당 1단계 지원 이력이 확인되지 않습니다.",
            "사업자등록 정보와 기업부설연구소 인정서를 확인합니다.",
        ])
        await expect(h.page.locator(".insight-grid")).to_contain_text("우리 회사 정보와 공고의 신청 조건")
        await h.stopped()
    finally:
        await h.close()


async def reanalysis_with_existing_result(browser, width, success):
    h = Harness(browser)
    h.list_rows[0].update(changeType="UNCHANGED_DOCUMENT", analysisStatus="COMPLETED", analysisAction="CHECKING")
    h.list_rows[1].update(changeType="UNCHANGED_DOCUMENT", analysisStatus="COMPLETED", analysisAction="REUSED")
    h.states[1] = dict(detail(pending=False, result=analysis("READY")), changeType="UNCHANGED_DOCUMENT",
                       analysisStatus="COMPLETED", analysisAction="REANALYZING")
    await h.start()
    try:
        await h.page.set_viewport_size({"width": width, "height": 1000})
        rows = h.page.locator(".document-row")
        await expect(rows.first).to_contain_text("변경 없음")
        await expect(rows.first).to_contain_text("분석 대상 확인 중")
        h.list_rows[0]["analysisAction"] = "REANALYZING"
        await h.page.clock.run_for(5001)
        await expect(rows.first).to_contain_text("재분석 중")
        await expect(rows.last).to_contain_text("기존 분석 활용")
        await h.open()
        meta = h.page.locator(".document-meta")
        await expect(meta).to_contain_text("재분석 중")
        await expect(meta).to_contain_text("변경 없음")
        await expect(h.page.get_by_text(SUMMARY, exact=True)).to_be_visible()
        h.states[1]["analysisAction"] = "REANALYZED" if success else "REANALYSIS_FAILED"
        if success:
            h.states[1]["analysis"] = analysis("READY", "새 분석 결과입니다.")
        await h.tick()
        await expect(meta).to_contain_text("재분석 완료" if success else "재분석 실패")
        await expect(h.page.get_by_text("새 분석 결과입니다." if success else SUMMARY, exact=True)).to_be_visible()
        if not success:
            await expect(h.page.get_by_text("재분석에 실패해 이전 분석 결과를 표시합니다.")).to_be_visible()
        await h.stopped()
    finally:
        await h.close()


async def opportunity_prose(browser, width):
    h = Harness(browser)
    priority, score = ("LOW", 43) if width == 390 else ("NORMAL", 72)
    h.list_rows[0].update(opportunityPriority=priority, opportunityScore=score)
    await h.start()
    try:
        await h.page.set_viewport_size({"width": width, "height": 920})
        result = analysis("READY", "공동연구 과제 발굴을 위한 기술협력 수요조사입니다.\n\n"
                                   "국내기관은 2027년 1월 25일까지 국문 수요조사서를 제출합니다.")
        result["keyPoints"] = [f"공고의 주요 조건 {i}입니다." for i in range(1, 8)]
        insight = "국내기관은 2027년 1월 25일까지 국문 수요조사서를 제출합니다."
        result["proposal"]["sections"][1]["body"] = insight
        result["opportunity"] = dict(
            settingsRevision=2, totalScore=score, priority=priority,
            dimensions=[
                dict(type="COMPANY_FIT", score=100,
                     reason="관심 산업 중 반도체가 공고의 지원 대상에 포함됩니다.",
                     breakdown=[
                         dict(label="관심 산업", score=40, maximum=40, description="반도체가 포함됩니다.",
                              quote="지원 분야는 반도체, 디스플레이입니다."),
                         dict(label="기술·과업", score=40, maximum=40, description="과업이 일치합니다."),
                         dict(label="참여 역할", score=20, maximum=20, description="역할이 일치합니다."),
                     ]),
                dict(type="BUSINESS_VALUE", score=45, reason="기존 사업 매력도 근거입니다."),
                dict(type="FEASIBILITY", score=45, reason="중소기업 2개사가 필요합니다. 세부 점수의 합은 55점이지만 신청 자격 여부가 확인되지 않아 실행 가능성을 45점으로 제한했습니다."),
                dict(type="URGENCY", score=35, reason="신청 마감은 2027년 1월 25일입니다. 마감까지 21일 남았습니다."),
            ])
        weights = [50, 20, 20, 10]
        if width == 390:
            weights = [40, 35, 20, 5]
            result["opportunity"]["weights"] = weights
        h.states[1] = detail(pending=False, result=result)
        list_badge = h.page.locator(".document-row__importance .badge").first
        colors = "node => [getComputedStyle(node).color, getComputedStyle(node).backgroundColor]"
        list_colors = await list_badge.evaluate(colors)
        await h.open()
        paragraphs = h.page.locator(".analysis-hero .summary-text p")
        await expect(paragraphs).to_have_count(2)
        await expect(paragraphs.last).to_contain_text("2027년 1월 25일")
        await expect(h.page.locator(".key-points li")).to_have_text([
            f"{i}공고의 주요 조건 {i}입니다." for i in range(1, 8)
        ])
        await expect(h.page.locator(".proposal-step p").last).to_have_text(insight)
        await expect(h.page.locator(".proposal-step p strong")).to_have_text("2027년 1월 25일까지")
        intro = await paragraphs.first.bounding_box()
        icon = await h.page.locator(".analysis-hero h3 svg").bounding_box()
        assert abs(intro["x"] - icon["x"]) < 1
        gap = await paragraphs.evaluate_all(
            "(p) => p[1].getBoundingClientRect().top - p[0].getBoundingClientRect().bottom"
        )
        assert abs(gap - 4) < 0.5, gap
        card = h.page.locator(".opportunity-card")
        assert await card.locator(".opportunity-total .badge").evaluate(colors) == list_colors
        await expect(card).to_contain_text("기존 사업 매력도 근거입니다.")
        await expect(card).not_to_contain_text("설정 버전")
        await expect(card).to_contain_text("관심 산업 중 반도체가 공고의 지원 대상에 포함됩니다.")
        await expect(card.locator(".opportunity-row p")).to_have_count(4)
        await expect(card.locator(".opportunity-row__label strong")).to_have_text(
            ["회사 적합도", "사업 매력도", "실행 가능성", "긴급도"]
        )
        await expect(card.locator(".opportunity-row__label span")).to_have_text(["100", "45", "45", "35"])
        await expect(card.locator(".opportunity-days")).to_have_text("21일")
        for row_element in await card.locator(".opportunity-row").all():
            metric = await row_element.locator(".opportunity-row__metric").bounding_box()
            reason = await row_element.locator("p").bounding_box()
            if width == 1440:
                assert reason["x"] > metric["x"] + metric["width"]
                # Single-line reasons are vertically centered next to the bar.
                assert abs(reason["y"] - metric["y"] - max(0, metric["height"] - reason["height"]) / 2) < 1
            else:
                assert reason["y"] > metric["y"] + metric["height"]
                assert abs(reason["x"] - metric["x"]) < 1
        await expect(card.locator("summary, details")).to_have_count(0)
        for text in ("근거 확인", "40/40", "20/20", "세부 점수", "45점으로 제한"):
            await expect(card).not_to_contain_text(text)
        toggle = card.get_by_role("button", name="점수 산정 기준")
        button = await toggle.bounding_box()
        badge = await card.locator(".opportunity-total .badge").bounding_box()
        assert button["height"] == badge["height"] == 24
        assert abs(button["y"] - badge["y"]) < 1
        first, second = [await item.bounding_box() for item in await card.locator(".insight-card").all()]
        assert abs(first["width"] - second["width"]) < 1
        if width == 1440:
            assert first["y"] == second["y"] and first["x"] < second["x"]
        else:
            assert first["x"] == second["x"] and first["y"] < second["y"]
        await expect(card.locator(".score-guide")).to_be_hidden()
        await toggle.click()
        await expect(card.locator(".score-guide")).to_be_visible()
        await expect(card.locator(".score-guide dd")).to_have_text([f"{value}%" for value in weights])
        assert await card.locator(".score-guide__bar span").evaluate_all(
            "segments => segments.map(node => Number(getComputedStyle(node).flexGrow))"
        ) == weights
        await expect(card.locator(".score-guide__limit")).to_contain_text("최대 49점")
        await expect(card).not_to_contain_text("관심 산업 40/40")
        assert await card.evaluate("node => node.scrollWidth <= node.clientWidth + 1")
        await toggle.click()
        await expect(card.locator(".score-guide")).to_be_hidden()
    finally:
        await h.close()


async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch(channel=os.environ.get("BROWSER_CHANNEL", "msedge"))
        try:
            await list_refreshes_until_analysis_finishes(browser)
            await opportunity_prose(browser, 1440)
            await opportunity_prose(browser, 390)
            await legacy_company_wording(browser, 1440)
            await legacy_company_wording(browser, 390)
            await reanalysis_with_existing_result(browser, 1440, True)
            await reanalysis_with_existing_result(browser, 390, False)
            await failure_labels_and_readable_reason(browser, 1440)
            await failure_labels_and_readable_reason(browser, 390)
            await waiting_to_ready(browser)
            for score in (0, 39, 40, 59, 60):
                await manual_proposal(browser, score)
            await terminal_without_result(browser, False)
            await terminal_without_result(browser, True)
            await initial_terminal(browser)
            await retry_errors(browser)
            await client_error_requires_manual_retry(browser)
            await slow_poll_is_singleflight_and_times_out(browser)
            await hidden_tab_pauses_and_resumes(browser)
            await closing_or_switching_ignores_late_response(browser, False)
            await closing_or_switching_ignores_late_response(browser, True)
        finally:
            await browser.close()
    print("PASS: desktop/mobile failure labels, original links, failure reasons, list refresh, analysis/proposal refresh, terminal stop, error retries, timeout, singleflight, visibility, close/switch isolation")


if __name__ == "__main__":
    asyncio.run(main())
