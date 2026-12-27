"""Verify proposal checklists are removed while summary evidence, strategy and meetings remain."""
import asyncio
import os
import re
from pathlib import Path
from urllib.parse import urlparse

from playwright.async_api import async_playwright, expect

BASE = os.environ.get("REVIEW_PREVIEW_URL", "http://127.0.0.1:4188")
OUT = Path(__file__).resolve().parents[1] / "dist" / "review-checks"
COMPANY = {
    "companyEvidenceId": "service:1",
    "confirmedFact": "회사는 제조 AI 에이전트 설계·개발 서비스를 제공합니다.",
    "strategicInterpretation": "제조 AI 실증 과업의 설계와 현장 적용에 활용합니다.",
}
LEGACY = {
    "confirmedFact": "제출서류로 참여기업의 최근 3개년 결산재무제표 제출을 요구합니다.",
    "strategicInterpretation": "재무제표 준비 여부를 확인합니다.",
}


ARCHIVE = "붙임 01. 연구개발계획서 등 관련양식.zip"
TITLES = [
    "산업기술혁신사업 연구개발계획서(통합형(세부))_으뜸기업",
    "산업기술혁신사업 연구개발계획서(통합형 총괄)_으뜸기업",
    "개인정보 및 과세정보 제공 활용 동의서, 연구윤리 청렴 및 보안서약서",
    "신청 자격 적정성 확인서_으뜸기업",
    "연구개발기관 대표의 참여의사 확인서(국내기관용)",
    "연구수행총량 및 연구자의 동시수행 과제수 준수 확약서",
    "수요기업 확약서_으뜸기업(붙임6, 비필수로 표기된 파일)",
    "평가결과 이의신청서",
]
FILES = ["1_1. (필수)" + TITLES[0], "1_2. (필수)" + TITLES[1],
    "3. (필수)" + TITLES[2], "5. (필수)" + TITLES[3], "첨부1. (필수)" + TITLES[4],
    "첨부3. (필수)연구수행총량(산업부) 및 연구자의 동시수행 과제수(전부처) 준수 확약서",
    "첨부4. (비필수)(국외기관용)산업기술혁신사업 참여의사 확인서"]
def note(title, source):
    return f"제출 여부 확인: {title} — 별도 제출 의무가 확인되지 않았습니다. {source}에서 제출 대상·조건과 상위 서류에 포함할 내용인지 확인합니다."
NOTES = [note(title, ARCHIVE if index < 7 else "붙임 02. 평가결과 이의신청서 양식.zip")
    for index, title in enumerate(TITLES)] + [note(title, title + ".hwpx") for title in FILES]
DECISIONS = ["참여 방식 결정: 주관연구개발기관 또는 공동연구개발기관의 역할을 결정합니다.",
    "수요기업 확보 및 확약서 제출 가능성을 확인합니다.", "기업부설연구소 보유 여부를 확인합니다.",
    "재무증빙 확보 가능성을 검토합니다.", "기관부담연구개발비의 현금비율을 논의합니다.",
    "IRIS 접수 담당자와 인증 절차를 정합니다.", "제출서류 대조 담당자를 정합니다.",
    "실증 범위를 확대할 것인가?"]


FINANCIAL = dict(
    title="결산재무제표", detail="최근 3개년 결산 재무제표(2023~2025) 원본 또는 사본(원본 대조필)",
    nextAction="결산재무제표를 준비합니다. 최근 3개년 결산 재무제표(2023~2025) 원본 또는 사본(원본 대조필). 기업이 2개 이상인 경우 압축 파일로 제출",
    stage="APPLICATION", requirementLevel="MANDATORY", appliesTo="참여기업",
    source=dict(origin="ATTACHMENT", attachmentName="붙임2 신청안내.hwpx", sectionTitle="제출서류",
                excerpt="최근 3개년 결산 재무제표(2023~2025) 원본 또는 사본(원본 대조필)"),
)
FINANCIAL_NOTES = [
    "결산재무제표(2023~2025) 원본 또는 원본대조필 사본 — 원본 대조필 절차와 담당자를 지정하여 확인합니다.",
    "중소기업확인서 — 보유 여부 및 유효기간을 확인합니다.",
]


async def main():
    OUT.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        page = await browser.new_page(viewport={"width": 1280, "height": 900})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        mode = "legacy"

        async def mock_api(route):
            assert route.request.method == "GET", "This check must never mutate server data"
            path = urlparse(route.request.url).path
            item = dict(
                detectionId=1, documentId=1, versionId=1, runId=1,
                organizationName="검증 기관", boardName="사업공고", title="제조 AI 실증 사업",
                changeType="NEW_DOCUMENT", attachmentCount=0, importance="HIGH",
                opportunityScore=80, opportunityPriority="HIGH", lastCheckedAt="2026-09-23T10:00:00",
            )
            paged = lambda content: dict(
                content=content, totalPages=1, totalElements=len(content),
                page=0, size=20, first=True, last=True,
            )
            if path == "/api/monitoring-runs":
                data = paged([dict(runId=1, requestedAt="2026-09-23T10:00:00",
                    triggerType="MANUAL", status="COMPLETED", totalSourceCount=1,
                    detectedDocumentCount=1, warningCount=0, reportTitle="보고서")])
            elif path == "/api/bookmarks/versions":
                data = []
            elif path == "/api/document-detections":
                data = paged([item])
            elif path == "/api/document-detections/1":
                matches = [COMPANY] if mode in ("company", "new") else [LEGACY] if mode == "legacy" else []
                strategy = dict(
                    decision="CONDITIONAL_GO", decisionReason="실증 파트너 확인 후 참여를 검토합니다.",
                    recommendedProject="제조 AI 에이전트 실증",
                    recommendedParticipation="제조기업과 역할을 협의해 AI 공급기업으로 참여합니다.",
                    alternativeParticipation="별도 기술 공급 기회를 검토합니다.",
                    capabilityMatches=matches, criticalGaps=[], stopCriteria=[],
                )
                if mode == "new":
                    strategy.update(
                        recommendedProject="반도체 제조설비 이상 징후 조기 감지 및 예지보전 AI 플랫폼",
                        decision="HOLD", decisionReason="제조기업 2개사 이상과 선행 사업 참여 이력을 확인한 뒤 공동연구를 제안합니다.",
                        keyPhrases=dict(
                            strategy=["선행 사업 참여 이력", "역할을 협의", "기술 공급 기회"],
                            idea=["점검 시점", "발생 시각", "다른 생산라인으로 확대"],
                            roles=["로그 확보 범위", "분석 시스템", "접수 시간과 방법"],
                            materials=["현장 적용", "같은 장비에서 비교"],
                            actions=["실증 참여 의사를 서면으로 확인", "실제 정비 건"],
                            agenda=["실증 범위를 확대"],
                            stops=["선행 단계 지원 이력이 없으면", "참여를 보류"]),
                        plan=dict(
                            goal="설비 로그와 정비 이력에서 고장 전 나타나는 패턴을 찾아 점검 시점을 안내합니다.",
                            steps=[
                                dict(title="데이터 연결", detail="설비 번호와 발생 시각으로 장비 로그와 정비 기록을 연결합니다."),
                                dict(title="이상 징후 탐지", detail="정상 운전 패턴과 비교해 부품별 이상 신호를 찾습니다."),
                                dict(title="현장 검증", detail="기존 경보와 비교해 고장 전 경고 시간과 오경보율을 측정합니다.")],
                            outcome="기존 OEE 시스템에 예지보전 모듈을 연동해 다른 생산라인으로 확대합니다.",
                            roles=[dict(participant="제조기업", responsibility="시험 장비를 제공합니다.", discussion="로그 확보 범위"),
                                   dict(participant="실증사업 문의처", responsibility="접수 절차를 안내받습니다.", discussion="접수 시간과 방법을 문의합니다."),
                                   dict(participant="우리 회사", responsibility="분석 시스템을 구축합니다.", discussion="연동 비용")],
                            writing=[dict(title="성능 검증", evaluationCriterion="성과지표의 적정성 및 현장 검증 방법의 구체성",
                                          detail="기존 경보와 예측 경보의 오경보율을 같은 장비에서 비교합니다."),
                                     dict(title="현장 적용", detail="정비 담당자와 경보 기준을 정합니다.")],
                            actions=[
                                dict(title="주관기관 후보의 참여 의사 확인", detail="연구개발 범위와 실증 계획을 제안합니다.",
                                     suggestedOwner="사업개발", material="1단계 협약서와 참여 회신",
                                     completionCriterion="선행 과제 이력과 실증 참여 의사를 서면으로 확인합니다."),
                                dict(title="실증 범위 합의", detail="대표 장비 한 대의 정비 이력과 로그를 연결합니다.",
                                     suggestedOwner="기술개발", material="샘플 로그와 실증 계획서",
                                     completionCriterion="고장 전후 로그를 실제 정비 건과 연결할 수 있습니다.")]),
                        stopCriteria=[
                            dict(type="OFFICIAL_REQUIREMENT", condition="선행 단계 지원 이력이 없으면 신청을 중단합니다.",
                                 rationale="주관기관이 충족해야 하는 조건입니다."),
                            dict(type="INTERNAL_RECOMMENDATION", condition="현장 로그가 부족하면 참여를 보류합니다.",
                                 rationale="예측 정확도를 평가하기 어렵습니다.")])
                if mode == "confirmed":
                    strategy["criticalGaps"] = [dict(gap="실증 현장", nextAction="실증 현장을 확인합니다.",
                                                     targetDate="2027-01-01")]
                preparation = dict(
                    meetingAgenda=DECISIONS + (["\n".join(NOTES[:4])] + NOTES[4:] if mode == "legacy" else []),
                    submissionReviewNotes=([] if mode == "legacy" else
                        FINANCIAL_NOTES if mode == "confirmed" else FINANCIAL_NOTES[:1] if mode == "covered" else NOTES),
                    eligibilityChecklist=[dict(title="업력 7년 이내 기업", detail="공고일 기준 업력을 확인합니다.",
                        nextAction="업력을 확인합니다.", requirementLevel="MANDATORY", stage="APPLICATION")],
                    submissionDocuments=[FINANCIAL] if mode in ("confirmed", "covered") else [], applicationDeadline=None, strategy=strategy,
                )
                proposal = dict(
                    sections=[], documentType="PROPOSAL_REQUEST", draftStatus="READY",
                    draftReason="제안 준비안입니다.", sourceAttachmentNames=[], templateSections=[],
                    draftSections=[], preparation=preparation, preparationSchemaVersion=17 if mode == "legacy" else 18,
                )
                analysis = dict(
                    summary="제조 AI 실증을 지원하는 공고입니다.", keyPoints=["실증 과업을 검토합니다."],
                    importance="HIGH", reason="회사 기술과 관련이 있습니다.", eligibility="REVIEW_REQUIRED",
                    favorableOrNot="NOT_APPLICABLE", proposal=proposal, opportunity=None,
                )
                data = dict(**item, originalUrl="https://example.org/notice",
                            businessType=dict(status="CLASSIFIED", code="RND", sources=[], details=[]),
                            publishedAt="2026-09-23T09:00:00", analysis=analysis, attachments=[],
                            participationGuide=dict(conditions=[], variants=[], rules=[dict(
                                section="BASIC", label="업력·창업", text="업력이 7년 이내인 기업이 대상입니다.",
                                scope=None, audience=None, details=[], exceptions=[], guidance=[], outcomes=[],
                                sources=[dict(origin="NOTICE_BODY", sectionTitle="신청 자격", excerpt="공고일 기준 업력 7년 이내 기업")])]))
                guide = data["participationGuide"]
                if mode == "new":
                    analysis["applicationDeadline"] = (
                        "과제 신청은 2027년 1월 11일 9시부터 2027년 1월 22일 18:00까지입니다. "
                        "접수 마감 전에 저장한 건만 2027년 1월 22일 20시까지 수정 제출할 수 있습니다."
                    )
                condition = guide["rules"][0]
                guide["rewriteStatus"] = "READY"
                guide["categories"] = [dict(code="COMPANY_REQUIREMENTS", label="참여기업 조건", rows=[
                    dict(code="BUSINESS_AGE", label="업력", availability="STATED", entries=[
                        dict(rule=condition, displayStatus="VERIFIED",
                             supportingQuotes=[condition["sources"][0]["excerpt"]])])])]
            elif path.endswith("/similar-notices"):
                data = dict(currentNotice={}, similarNotices=[])
            elif path.endswith("/proposal-sources") or path.endswith("/proposal-drafts"):
                data = []
            elif path.endswith("/proposal-drafts/state"):
                data = dict(drafts=[], running=[])
            else:
                raise AssertionError(path)
            await route.fulfill(json=dict(isSuccess=True, data=data, message="OK"))

        await page.route("https://**/*", lambda route: route.abort())
        await page.route("**/api/**", mock_api)
        await page.add_init_script("sessionStorage.setItem('govinsight.accessToken', 'browser-test-placeholder')")
        for mode in ("legacy", "new", "confirmed", "covered"):
            await page.set_viewport_size({"width": 1280, "height": 960})
            await page.goto(BASE + "/documents")
            await page.locator(".document-row").click()
            await page.get_by_role("button", name="사업 제안", exact=True).click()
            panel = page.locator(".proposal-preparation")
            if mode == "new":
                await expect(panel.locator("#proposal-strategy .brief-split h4")).to_have_text(
                    ["추천 참여 방식", "조건 미충족 시 대안"])
                alternative = panel.locator(".brief-alternative")
                await expect(alternative).to_have_css("background-color", "rgb(255, 249, 223)")
                await expect(alternative.locator("p")).to_have_css("color", "rgb(73, 57, 21)")
                await expect(alternative).to_contain_text("조건 미충족 시 대안")
                markers = panel.locator("#proposal-strategy p strong")
                await expect(markers).to_have_text(["선행 사업 참여 이력", "역할을 협의", "기술 공급 기회"])
                assert await markers.evaluate_all("""nodes => nodes.every(el =>
                    getComputedStyle(el).color === getComputedStyle(el.parentElement).color &&
                    getComputedStyle(el).backgroundImage.includes('linear-gradient'))""")
                idea = panel.locator(".brief-idea")
                idea_toggle = panel.locator("summary").filter(has_text="아이템")
                await expect(idea_toggle).to_be_visible()
                await expect(idea).to_be_hidden()
                await idea_toggle.click()
                await expect(idea).to_be_visible()
                await expect(panel.locator(".brief-product svg")).to_be_visible()
                heads = panel.locator(".brief-section > summary")
                assert await heads.evaluate_all(
                    "nodes => nodes.length === 5 && nodes.every(el => el.innerText.trim() === el.querySelector('h3').innerText.trim())")
                memo = panel.locator(".brief-memo")
                await expect(memo).to_be_hidden()
                await panel.locator("summary").filter(has_text="실행 계획").click()
                await expect(memo).to_be_visible()
                await expect(memo).to_contain_text("2027년 1월 22일 18:00")
                await expect(memo).to_contain_text("저장한 건만 2027년 1월 22일 20시")
                await expect(panel.locator(".brief-actions")).to_contain_text("완료 기준")
                await expect(panel.locator(".brief-result").first).to_contain_text("실증 참여 의사")
                await expect(panel.locator(".brief-actions")).to_be_visible()
                steps = panel.locator("ol.brief-actions > li")
                await expect(steps.locator(".brief-number")).to_have_text(["01", "02"])
                await expect(steps.locator(".brief-material, .lucide-paperclip")).to_have_count(0)
                await expect(panel.locator(".brief-actions")).not_to_contain_text("확인 자료")
                await expect(panel.locator(".brief-actions")).not_to_contain_text("1단계 협약서와 참여 회신")
                await expect(steps.last.locator(".brief-result")).to_contain_text("기술개발")
                assert await steps.first.evaluate("el => getComputedStyle(el, '::before').width === '1px'")
                assert await steps.last.evaluate("el => getComputedStyle(el, '::before').content === 'none'")
                await expect(panel.locator(".brief-flow > div")).to_have_count(3)
                await expect(panel.locator(".brief-roles")).to_be_hidden()
                await expect(panel.locator(".brief-actions")).to_contain_text("사업개발")
                await page.set_viewport_size({"width": 1280, "height": 1800})
                await panel.screenshot(style=".drawer__top { visibility: hidden; }", path=str(OUT / "proposal-overview.png"))
                await panel.get_by_role("button", name="전체 펼치기").click()
                await expect(panel.locator(".brief-roles")).to_be_visible()
                await expect(panel.locator(".brief-roles")).not_to_contain_text("실증사업 문의처")
                await expect(panel.locator(".brief-contact")).to_contain_text("실증사업 문의처")
                await expect(panel.locator(".brief-contact")).to_contain_text("접수 시간과 방법을 문의합니다.")
                await expect(panel.locator(".brief-stop")).to_have_count(2)
                await expect(panel.locator(".brief-criterion")).to_have_count(1)
                await expect(panel.locator(".brief-writing p + .brief-criterion")).to_contain_text("성과지표의 적정성")
                rows = panel.locator(".brief-writing")
                await expect(rows).to_have_count(3)
                starts = await rows.evaluate_all("rows => rows.map(row => row.lastElementChild.getBoundingClientRect().left)")
                assert max(starts) - min(starts) < 1, starts
                # The strategy has three independent reading areas. Both columns of a case share one.
                areas = panel.locator(".brief-summary, .brief-split > div, .brief-writing")
                await expect(areas).to_have_count(6)
                colors = "nodes => nodes.map(el => getComputedStyle(el, '::after').backgroundColor)"
                await page.mouse.move(0, 0)
                await page.emulate_media(reduced_motion="reduce")
                initial = await areas.evaluate_all(colors)
                for index in range(6):
                    area = areas.nth(index)
                    targets = [area] if index < 3 else [area.locator(":scope > :first-child"), area.locator(":scope > :last-child")]
                    for target in targets:
                        await target.hover()
                        current = await areas.evaluate_all(colors)
                        assert [i for i in range(6) if current[i] != initial[i]] == [index], current
                        if index == 2:
                            assert current[index] == "rgb(255, 245, 203)"
                await page.mouse.move(0, 0)
                assert await areas.evaluate_all(colors) == initial
                await page.emulate_media(reduced_motion="no-preference")
                await panel.get_by_role("button", name="전체 접기").click()
                await expect(idea).to_be_hidden()
                await expect(panel.locator(".brief-actions")).to_be_hidden()
                await expect(memo).to_be_hidden()
                await expect(page.locator(".proposal-writer")).to_be_visible()
                await panel.get_by_role("button", name="전체 펼치기").click()
                await expect(idea).to_be_visible()
                await page.get_by_role("button", name="사업 요약", exact=True).click()
                await page.get_by_role("button", name="사업 제안", exact=True).click()
                await expect(idea_toggle).to_be_visible()
                await expect(idea).to_be_hidden()
                await expect(panel.locator(".brief-actions")).to_be_visible()
                await panel.get_by_role("button", name="전체 펼치기").click()
                await expect(idea).to_be_visible()
            else:
                await expect(panel.locator(".brief-idea")).to_have_count(0)
                await expect(page.locator("#proposal-strategy")).to_contain_text("제조 AI 에이전트 실증")
            if mode == "confirmed":
                await panel.locator("summary").filter(has_text="실행 계획").click()
                await expect(panel).to_contain_text("권장 목표일 2027-01-01")
                await expect(panel.locator(".brief-memo")).to_have_count(0)
            await panel.locator("summary").filter(has_text="회의 안건").click()
            await expect(page.locator(".meeting-agenda > li")).to_have_count(8)
            await expect(page.locator(".meeting-agenda")).to_contain_text("실증 범위를 확대할지 결정합니다.")
            if mode == "new":
                for selector, phrases in [
                    (".brief-idea", ["점검 시점", "발생 시각", "다른 생산라인으로 확대"]),
                    (".brief-roles", ["로그 확보 범위", "분석 시스템"]),
                    (".brief-contact", ["접수 시간과 방법"]),
                    (".brief-writing", ["현장 적용", "같은 장비에서 비교"]),
                    (".brief-actions", ["실증 참여 의사를 서면으로 확인", "실제 정비 건"]),
                    (".meeting-agenda", ["실증 범위를 확대"]),
                    (".brief-stop", ["선행 단계 지원 이력이 없으면", "참여를 보류"]),
                ]:
                    highlights = panel.locator(selector + " strong.brief-highlight")
                    await expect(highlights).to_have_text(phrases)
                    assert await highlights.evaluate_all("""nodes => nodes.every(el =>
                        getComputedStyle(el).backgroundImage.includes('linear-gradient'))""")
            await expect(page.locator(".meeting-agenda")).not_to_contain_text("제출 여부 확인:")
            await expect(page.locator(".submission-reviews")).to_have_count(0)
            await expect(page.locator("#proposal-eligibility, #proposal-documents, .preparation-checklist")).to_have_count(0)
            await expect(page.locator(".proposal-section-nav, .strategy-gaps")).to_have_count(0)
            await expect(page.get_by_text("지원 조건 체크리스트", exact=True)).to_have_count(0)
            await expect(page.get_by_text("제출 서류 체크리스트", exact=True)).to_have_count(0)
            await expect(page.locator(".proposal-preparation + .proposal-writer h3")).to_have_text("제안서 초안")
            for width in (1440, 768, 390, 320):
                await page.set_viewport_size({"width": width, "height": 960})
                if mode == "new":
                    await panel.locator("#proposal-strategy").screenshot(
                        style=".drawer__top { visibility: hidden; }", path=str(OUT / f"strategy-{width}.png"))
                assert await panel.evaluate("""el => [el, ...el.querySelectorAll('.analysis-panel, .brief-row, .brief-actions li, .analysis-heading')]
                    .every(node => node.scrollWidth <= node.clientWidth + 1)"""), (mode, width)
                await panel.screenshot(style=".drawer__top { visibility: hidden; }", path=str(OUT / f"{mode}-{width}.png"))
            await page.get_by_role("button", name="사업 요약", exact=True).click()
            await expect(page.get_by_text("업력이 7년 이내인 기업이 대상입니다.", exact=True)).to_be_visible()
            count = 1 if mode in ("confirmed", "covered") else 0
            if count:
                documents = page.get_by_role("table", name="제출서류 안내", exact=True)
                await expect(documents).to_contain_text("결산재무제표")
                await documents.get_by_role("button", name="결산재무제표 원문 근거 확인", exact=True).click()
                await expect(documents.get_by_role("region", name="결산재무제표 제출 조건")).to_be_visible()
                await expect(documents).to_contain_text("2023~2025")
                await expect(documents).to_contain_text("원본 대조필")
                await expect(documents.get_by_title(FINANCIAL["source"]["attachmentName"], exact=True)).to_be_visible()
                toggle = documents.get_by_role("button", name=re.compile("^결산재무제표 원문 근거 (?:확인|접기)$"))
                await expect(toggle).to_have_accessible_name("결산재무제표 원문 근거 접기")
                await toggle.focus()
                await page.keyboard.press("Space")
                await expect(toggle).to_have_accessible_name("결산재무제표 원문 근거 확인")
                await expect(documents.get_by_role("region", name="결산재무제표 원문 근거")).to_have_count(0)
                for width in (1440, 768, 390, 320):
                    await page.set_viewport_size({"width": width, "height": 960})
                    assert await documents.evaluate("el => el.scrollWidth <= el.clientWidth + 1"), width
                    await documents.screenshot(path=str(OUT / f"summary-documents-{mode}-{width}.png"))
            else:
                await expect(page.get_by_text("제출서류는 원문에서 확인해 주세요", exact=True)).to_be_visible()
            await page.get_by_role("button", name="사업 제안", exact=True).click()
            await expect(page.locator("#proposal-eligibility, #proposal-documents")).to_have_count(0)
        assert not errors, errors
        await browser.close()
        print("PASS: proposal plans, legacy strategies, meetings, writer and summary evidence at four widths.")


asyncio.run(main())
