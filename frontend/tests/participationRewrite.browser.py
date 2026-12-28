"""Server-owned eligibility wording, empty states and grouped condition interaction regression.
All APIs are mocked GET requests; extraction, retries and paid model APIs are blocked.
"""
import asyncio
import copy
import importlib.util
import re
import sys
from pathlib import Path

from playwright.async_api import async_playwright, expect

sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("summary", Path(__file__).with_name("businessSummary.browser.py"))
summary = importlib.util.module_from_spec(spec)
spec.loader.exec_module(summary)
OUT = Path("frontend/dist/participation-rewrite-checks")
AGE = "공고일 기준 업력 7년 이상의 중소기업이어야 합니다."
AGE_QUOTE = "□ (신청자격) 공고일 기준 업력 7년 이상 중소기업\n※ 단, 추천기업은 업력 7년 미만도 가능"
AGE_NOTE = "단, 추천기업은 업력 7년 미만도 신청할 수 있습니다."
REVENUE = "최근 3개년 매출액 100억원을 1회 이상 달성한 기업이어야 합니다."
UNRESOLVED = "[표]\n신청자격 및 신청요건\t세부 적용 대상은 원문 참조"


def entry(text, section="BASIC", verified=True, extra_sources=False, scope=None, quote=None, audience=None, notes=None):
    source = dict(origin="NOTICE_BODY", attachmentName=None, sectionTitle="신청자격 및 신청요건", location=None, excerpt=quote or text)
    sources = [source]
    if extra_sources:
        sources.append(dict(source, origin="ATTACHMENT", attachmentName="사업 공고문.pdf", location="3쪽"))
    return dict(displayStatus="VERIFIED" if verified else "EVIDENCE_ONLY", context=None, relation=None, relatedCriteria=[],
                rule=dict(section=section, label="조건", text=text, scope=scope, audience=audience,
                          details=[], exceptions=notes or [], guidance=[], outcomes=[], sources=sources))


def guide(status="READY"):
    verified = status == "READY"
    conditions = [
        ("BUSINESS_FORM", entry("창업기업 지원역량을 보유한 공공기관 또는 민간기관이 지원 대상입니다.", verified=verified, audience="주관기관")),
        ("BUSINESS_AGE", entry(AGE, verified=verified, extra_sources=True, scope="공통", quote=AGE_QUOTE, notes=[AGE_NOTE])),
        ("REVENUE", entry(REVENUE, verified=verified, scope="점프업100", notes=["기준 기간은 2023~2025년입니다."])),
        ("IP", entry("등록 특허를 보유한 기업은 가점 2점을 부여합니다.", "PREFERENCE", verified)),
        ("SECTOR", entry("제조업(C10~C34)을 주된 사업으로 영위해야 합니다.", verified=verified)),
        ("EXPERIENCE", entry("최근 1년간 공공기관 계약실적은 10억원 이하여야 합니다.", verified=verified)),
        ("CREDIT", entry("기업신용평가등급이 B 미만인 기업은 신청할 수 없습니다.", "EXCLUSION", verified)),
    ]
    rows = [dict(code=code, label=code, status="STATED", entries=[value]) for code, value in conditions]
    # Unselected sources may repeat in the response but must not add a standalone card.
    for row in rows:
        row["entries"] += [entry("", "EVIDENCE", False, quote=UNRESOLVED)]
    return dict(conditions=[], rules=[], variants=[], rewriteStatus=status,
                categories=[dict(code="COMPANY_REQUIREMENTS", label="신청 자격", rows=rows)])


async def assert_attachment_link(region, url=None):
    await expect(region.locator("blockquote")).to_have_count(0)
    link = region.get_by_role("link", name="첨부파일 바로가기", exact=True)
    if url is None:
        await expect(region.locator(".business-summary__evidence-file a")).to_have_count(0)
        return
    await expect(link).to_have_attribute("href", url)
    await expect(link).to_have_attribute("target", "_blank")


async def assert_responsive_condition_groups(region, width):
    await expect(region.get_by_role("table")).to_have_count(0)
    await expect(region.locator(".participation-guide__notes-button, .participation-guide__evidence-button")).to_have_count(0)
    content=region.locator(".participation-guide__main, .participation-guide__context, .participation-guide__notes:visible")
    assert await content.evaluate_all("""elements => elements.every(element => {
        const box=element.getBoundingClientRect();
        const group=element.closest('.participation-guide__group').getBoundingClientRect();
        return element.scrollHeight<=element.clientHeight+1 && element.scrollWidth<=element.clientWidth+1
            && box.left>=group.left-1 && box.right<=group.right+1;
    })"""), (width,"unclipped conditions and business badges")
    assert await region.evaluate("e=>e.scrollWidth<=e.clientWidth+1"),width


async def assert_collapsed_notes(region):
    for rule in await region.locator('.participation-guide__rule').filter(has=region.page.locator('.participation-guide__notes li')).all():
        button=rule.locator('.participation-guide__condition-toggle')
        notes=rule.locator('.participation-guide__notes')
        count=await notes.locator('li').count()
        assert count>0
        await expect(button).to_have_attribute('aria-expanded','false')
        await expect(button).to_have_attribute('aria-label',re.compile(rf'세부 설명 {count}개$'))
        await expect(notes).to_be_hidden()


async def set_all_notes(region, opened):
    for rule in await region.locator('.participation-guide__rule').filter(has=region.page.locator('.participation-guide__notes li')).all():
        button=rule.locator('.participation-guide__condition-toggle')
        notes=rule.locator('.participation-guide__notes')
        originals=await notes.locator('li').all_text_contents()
        if (await button.get_attribute('aria-expanded')=='true')!=opened:
            await button.click()
        await expect(button).to_have_attribute('aria-expanded',str(opened).lower())
        await expect(notes.locator('li')).to_have_text(originals)
        if opened:
            await expect(notes).to_be_visible()
        else:
            await expect(notes).to_be_hidden()


async def check(browser):
    h=await summary.refresh.Harness(browser).start()
    try:
        data=summary.ready()
        data['participationGuide']=guide('PENDING')
        h.states[1]=data
        await h.open(analysis_tab=False)
        region=h.page.get_by_role('region',name='신청 자격',exact=True)
        await expect(region.locator('.participation-guide__group')).to_have_count(0)
        await expect(region.get_by_role('status')).to_be_visible()
        await expect(region.locator('blockquote')).to_have_count(0)
        before=h.counts[1]
        ready=copy.deepcopy(data)
        ready['participationGuide']=guide()
        h.states[1]=ready
        await h.page.clock.run_for(3100)
        await h.wait_request(1,before+1)
        expected=[v['entries'][0]['rule']['text'] for v in ready['participationGuide']['categories'][0]['rows']]
        await expect(region.locator('.participation-guide__main')).to_have_text(expected)
        await expect(region.get_by_role('status')).to_have_count(0)
        await expect(region.locator('.participation-guide__condition-toggle')).to_have_count(7)
        await expect(region.locator('.participation-guide__group-heading h4')).to_have_text([
            '신청 주체','업력','매출·수출','특허·인증·지정','업종·품목·서비스','실적·수행 역량','지원 제외 대상'])
        await expect(region.locator('.participation-guide__number')).to_have_text(['01'] * 7)
        await expect(region.locator('[data-condition-kind="preference"]')).to_have_count(1)
        await expect(region.locator('[data-condition-kind="exclusion"]')).to_have_count(1)
        await expect(region.locator('[data-criterion] [data-condition-kind="exclusion"]')).to_have_count(0)
        await expect(region.locator('.participation-guide__groups > section').last).to_have_class(re.compile('participation-guide__exclusions'))
        await expect(region.locator('.participation-guide__unscoped:visible')).to_have_count(0)
        await expect(region.locator('.participation-guide__audience')).to_have_text('주관기관')
        await region.get_by_role('navigation',name='신청 자격 항목 바로가기',exact=True).get_by_role('link',name='매출·수출',exact=True).click()
        await expect(region.locator('[data-criterion="REVENUE"]')).to_be_focused()
        await assert_collapsed_notes(region)
        age=region.locator('[data-criterion="BUSINESS_AGE"]')
        toggle=age.locator('.participation-guide__condition-toggle')
        await toggle.focus()
        await toggle.press('Enter')
        await expect(age.locator('.participation-guide__notes li')).to_have_text([AGE_NOTE])
        await expect(age.locator('.business-summary__evidence-location')).to_have_text('쪽수를 찾지 못했어요')
        await assert_attachment_link(age)
        await expect(age).not_to_contain_text('□ (신청자격)')
        await region.get_by_label('원문 선택',exact=True).select_option('1')
        await expect(age.locator('.business-summary__evidence-location')).to_have_text('3쪽')
        await expect(age.locator('.business-summary__evidence-icon span')).to_have_text('PDF')
        await expect(age.locator('blockquote, summary')).to_have_count(0)
        await assert_attachment_link(age, 'https://example.org/notice.pdf')
        await toggle.press('Space')
        await expect(age.locator('.participation-guide__notes')).to_be_hidden()
        await expect(region.locator('blockquote')).to_have_count(0)
        await h.stopped()
        OUT.mkdir(parents=True,exist_ok=True)
        for width in (1440,768,390,320):
            await h.page.set_viewport_size(dict(width=width,height=1100))
            await assert_responsive_condition_groups(region,width)
            await expect(region.locator('.participation-guide__main')).to_have_text(expected)
            await expect(region.locator('.participation-guide__rule')).to_have_count(7)
            await region.scroll_into_view_if_needed()
            await h.page.screenshot(path=str(OUT/f'verified-{width}.png'))
            await toggle.press('Enter')
            await expect(age.locator('.participation-guide__notes')).to_be_visible()
            await expect(age.locator('.business-summary__evidence-location')).to_have_text('쪽수를 찾지 못했어요')
            await assert_attachment_link(age)
            await assert_responsive_condition_groups(region,width)
            await toggle.press('Space')
        await toggle.press('Enter')
        second=copy.deepcopy(ready)
        second.update(summary.refresh.row(2))
        h.states[2]=second
        await h.page.get_by_role('button',name='목록으로',exact=True).click()
        await h.open(identifier=2,analysis_tab=False)
        await expect(region.locator('blockquote')).to_have_count(0)
        await expect(region.locator('button[aria-expanded="true"]')).to_have_count(0)
        await assert_collapsed_notes(region)
        assert not h.errors and not h.unexpected,(h.errors,h.unexpected)
    finally:
        await h.close()


async def legacy_categories(browser):
    """Cached categories can include unrelated fields and unverified or obsolete wording."""
    h = await summary.refresh.Harness(browser).start()
    try:
        data = summary.ready()
        value = guide()
        rows = value["categories"][0]["rows"]
        credit = entry("신청일 기준 신용등급이 B 이상이어야 합니다.")
        rows[-1]["entries"].append(credit)
        rows[0]["entries"].append(entry("노출하면 안 되는 미검증 신청 주체", verified=False))
        value["rules"] = [entry("예전 화면의 요약 조건")["rule"]]
        value["categories"] = [
            dict(code="FINANCIAL", label="재무 요건", rows=[rows[2], rows[-1]]),
            dict(code="COMPANY", label="기업 기본 요건", rows=[
                dict(code="LOCATION", label="소재지", status="STATED", entries=[entry("이전 분류의 소재지 조건")]),
                *rows[:2], *rows[3:-1],
            ]),
        ]
        data["participationGuide"] = value
        h.states[1] = data
        await h.open(analysis_tab=False)
        region = h.page.get_by_role("region", name="신청 자격", exact=True)
        await expect(region.locator("[data-criterion]")).to_have_count(7)
        await expect(region.locator(".participation-guide__group-heading h4")).to_have_text([
            "신청 주체", "업력", "매출·수출", "특허·인증·지정", "업종·품목·서비스", "실적·수행 역량", "신용·재무 요건", "지원 제외 대상",
        ])
        await expect(region.locator('[data-criterion="CREDIT"]')).to_contain_text(credit["rule"]["text"])
        await expect(region.locator('[data-criterion="CREDIT"] [data-condition-kind="exclusion"]')).to_have_count(0)
        for hidden in ("노출하면 안 되는 미검증 신청 주체", "예전 화면의 요약 조건", "이전 분류의 소재지 조건"):
            await expect(region).not_to_contain_text(hidden)
        for width in (1440, 768, 390, 320):
            await h.page.set_viewport_size(dict(width=width, height=1000))
            await assert_responsive_condition_groups(region, width)
        assert not h.errors and not h.unexpected, (h.errors, h.unexpected)
    finally:
        await h.close()


async def source_only_states(browser):
    for status in ("READY", "UNAVAILABLE", None):
        h = await summary.refresh.Harness(browser).start()
        try:
            data = summary.ready()
            value = entry("", "EVIDENCE", False, extra_sources=True, quote=UNRESOLVED)
            data["participationGuide"] = dict(conditions=[], rewriteStatus=status, categories=[
                dict(code="COMPANY_REQUIREMENTS", label="신청 자격", rows=[
                    dict(code="BUSINESS_FORM", label="신청 주체", status="REVIEW_REQUIRED", entries=[copy.deepcopy(value) for _ in range(28)])
                ])]) if status else None
            h.states[1] = data
            await h.open(analysis_tab=False)
            region = h.page.get_by_role("region", name="신청 자격", exact=True)
            await expect(region.get_by_role("table")).to_have_count(0)
            await expect(region.get_by_role("status")).to_have_count(0)
            await expect(region).to_contain_text("완료하지 못했습니다" if status == "UNAVAILABLE" else "정리된 신청 조건을 찾지 못했습니다")
            await expect(region).not_to_contain_text("재시도")
            await expect(region.locator("blockquote")).to_have_count(0)
            await expect(region.locator(".participation-guide__unresolved")).to_have_count(0)
            await expect(region.get_by_role("button")).to_have_count(0)
            for width in (1440, 390, 320):
                await h.page.set_viewport_size(dict(width=width, height=1000))
                assert await region.evaluate("e => e.scrollWidth <= e.clientWidth + 1"), (status, width)
                await region.scroll_into_view_if_needed()
                await h.page.screenshot(path=str(OUT / f"source-only-{status}-{width}.png"))
            await h.stopped()
            assert not h.errors and not h.unexpected, (h.errors, h.unexpected)
        finally:
            await h.close()


async def server_text_and_exact_duplicates(browser):
    h = await summary.refresh.Harness(browser).start()
    try:
        data = summary.ready()
        text = '기관은 <img src=x onerror="window.__injected=true"> 자격을 확인해야 합니다.'
        first = entry(text, scope="모델이 제공한 유형", audience="모델이 제공한 역할")
        second = copy.deepcopy(first)
        second["rule"]["sources"] = [dict(first["rule"]["sources"][0], origin="ATTACHMENT",
                                         attachmentName="사업 공고문.pdf", excerpt="다른 형식의 실제 원문")]
        different = copy.deepcopy(first)
        different["rule"]["text"] = "기관은 자격을 확인해야 합니다."
        different_scope = copy.deepcopy(first)
        different_scope["rule"]["scope"] = "다른 유형"
        data["participationGuide"] = dict(conditions=[], rewriteStatus="READY", categories=[
            dict(code="COMPANY_REQUIREMENTS", label="신청 자격", rows=[
                dict(code="BUSINESS_FORM", label="신청 주체", status="STATED", entries=[first, second, different, different_scope])
            ])])
        h.states[1] = data
        await h.open(analysis_tab=False)
        region = h.page.get_by_role("region", name="신청 자격", exact=True)
        await expect(region.locator(".participation-guide__main")).to_have_text([text, different["rule"]["text"], text])
        await expect(region.locator(".participation-guide__number")).to_have_text(["01", "02", "03"])
        await expect(region.get_by_role("navigation")).to_have_count(0)
        await expect(region.locator("img")).to_have_count(0)
        assert await h.page.evaluate("window.__injected === undefined")
        await region.locator(".participation-guide__condition-toggle").first.press("Enter")
        await expect(region.get_by_label("원문 선택", exact=True).locator("option")).to_have_count(2)
        await region.get_by_label("원문 선택", exact=True).select_option("1")
        await expect(region.locator("blockquote")).to_have_count(0)
        await assert_attachment_link(region, "https://example.org/notice.pdf")
        assert not h.errors and not h.unexpected, (h.errors, h.unexpected)
    finally:
        await h.close()


async def selected_program_retains_common_conditions(browser):
    h = await summary.refresh.Harness(browser).start()
    try:
        data = summary.ready()
        entries = [entry(f"특허 {index + 1}건을 보유한 중소기업이 지원 대상입니다.", scope=f"사업유형{index + 1}") for index in range(6)]
        entries += [entry("국내 중소기업이 지원 대상입니다.", scope="공통"), entry("기업부설연구소를 보유한 기업이 지원 대상입니다.")]
        entries[2]["rule"]["details"] = ["최근 3개년(’23~’25년) 실적을 기준으로 확인"]
        entries[2]["rule"]["exceptions"] = ["창업 3년 미만 추천기업도 신청대상에 포함"]
        entries[2]["rule"]["sources"][0]["excerpt"] += "\n" + "\n".join(entries[2]["rule"]["details"] + entries[2]["rule"]["exceptions"])
        data["participationGuide"] = dict(conditions=[], rules=[], variants=[], rewriteStatus="READY", categories=[
            dict(code="COMPANY_REQUIREMENTS", label="신청 자격", rows=[dict(code="BUSINESS_FORM", label="신청 주체", status="STATED", entries=entries)])])
        h.states[1] = data
        await h.open(analysis_tab=False)
        region = h.page.get_by_role("region", name="신청 자격", exact=True)
        await expect(region.locator(".participation-guide__main")).to_have_count(8)
        before = h.counts[1]
        await region.get_by_label("해당 사업", exact=True).select_option("사업유형3")
        await expect(region.locator(".participation-guide__main")).to_have_count(3)
        await expect(region.locator(".participation-guide__program:visible")).to_have_text(["사업유형3", "전체 사업 공통"])
        await expect(region.locator(".participation-guide__number")).to_have_text(["01", "02", "03"])
        await assert_collapsed_notes(region)
        await set_all_notes(region, True)
        await expect(region.locator(".participation-guide__notes:visible")).to_have_count(1)
        await expect(region.locator(".participation-guide__notes li")).to_have_text(["최근 3개년(’23~’25년) 실적을 기준으로 확인", "창업 3년 미만 추천기업도 신청대상에 포함"])
        await assert_attachment_link(region)
        await expect(region).to_contain_text("기업부설연구소를 보유한 기업이 지원 대상입니다.")
        await region.get_by_label("해당 사업", exact=True).select_option(label="전체 사업")
        await expect(region.locator(".participation-guide__main")).to_have_count(8)
        assert h.counts[1] == before
        assert not h.errors and not h.unexpected, (h.errors, h.unexpected)
    finally:
        await h.close()


async def disappearing_program_filter_restores_all_conditions(browser):
    h = await summary.refresh.Harness(browser).start()
    try:
        data = summary.ready()
        entries = [entry(f"특허 {index + 1}건을 보유한 중소기업이 지원 대상입니다.", scope=f"사업유형{index + 1}") for index in range(8)]
        data["participationGuide"] = dict(conditions=[], rules=[], variants=[], rewriteStatus="PENDING", categories=[
            dict(code="COMPANY_REQUIREMENTS", label="신청 자격", rows=[dict(code="BUSINESS_FORM", label="신청 주체", status="STATED", entries=entries)])])
        h.states[1] = data
        await h.open(analysis_tab=False)
        region = h.page.get_by_role("region", name="신청 자격", exact=True)
        await expect(region.locator(".participation-guide__main")).to_have_count(8)
        await region.get_by_label("해당 사업", exact=True).select_option("사업유형3")
        await expect(region.locator(".participation-guide__main")).to_have_count(1)
        updated = copy.deepcopy(data)
        updated["participationGuide"]["rewriteStatus"] = "READY"
        updated["participationGuide"]["categories"][0]["rows"][0]["entries"] = entries[:3]
        h.states[1] = updated
        before = h.counts[1]
        await h.page.clock.run_for(3100)
        await h.wait_request(1, before + 1)
        await expect(region.get_by_label("해당 사업", exact=True)).to_have_count(0)
        await expect(region.locator(".participation-guide__main")).to_have_count(3)
        assert not h.errors and not h.unexpected, (h.errors, h.unexpected)
    finally:
        await h.close()


async def cached_business_labels(browser):
    h = await summary.refresh.Harness(browser).start()
    try:
        data = summary.ready()
        text = "창업도시 조성 프로젝트를 추진하는 광역자치단체(시·도)를 모집합니다."
        values = [
            entry(text, scope="실제 사업·과제유형(명시공통='공통')", audience="신청역할"),
            entry("신청기관은 지원역량을 보유해야 합니다.", scope="공통", audience="주관기관"),
            entry("신청기업은 업력 7년 이내여야 합니다.", scope="초기창업패키지 · 일반형", audience="창업기업"),
        ]
        data["participationGuide"] = dict(conditions=[], rules=[], variants=[], rewriteStatus="READY", categories=[
            dict(code="COMPANY_REQUIREMENTS", label="신청 자격", rows=[
                dict(code="BUSINESS_FORM", label="신청 주체", status="STATED", entries=values)])])
        h.states[1] = data
        await h.open(analysis_tab=False)
        region = h.page.get_by_role("region", name="신청 자격", exact=True)
        for width in (1440, 390, 320):
            await h.page.set_viewport_size(dict(width=width, height=1100))
            await assert_responsive_condition_groups(region, width)
            await expect(region).not_to_contain_text("실제 사업·과제유형")
            await expect(region).not_to_contain_text("신청역할")
            await expect(region).not_to_contain_text("적용 유형")
            await expect(region.locator(".participation-guide__unscoped:visible")).to_have_count(0)
            await expect(region.locator(".participation-guide__program:visible")).to_have_text(["전체 사업 공통", "초기창업패키지 · 일반형"])
            await expect(region.locator(".participation-guide__audience:visible")).to_have_text(["주관기관", "창업기업"])
            await expect(region.locator(".participation-guide__role:visible")).to_have_count(0)
            await expect(region.locator(".participation-guide__main")).to_have_text([value["rule"]["text"] for value in values])
            await region.scroll_into_view_if_needed()
            await region.screenshot(path=str(OUT / f"business-labels-{width}.png"))
        await region.locator(".participation-guide__condition-toggle").first.press("Enter")
        await assert_attachment_link(region)
        await h.stopped()
        assert not h.errors and not h.unexpected, (h.errors, h.unexpected)
    finally:
        await h.close()


async def mixed_recruitment_scopes(browser):
    h = await summary.refresh.Harness(browser).start()
    try:
        data = summary.ready()
        applicants = [entry(text) for text in (
            "협회·단체는 주무부처에 등록된 비영리법인이어야 합니다.",
            "연구기관은 법령에 따른 연구기관이어야 합니다.",
            "기업지원기관은 해당 사업을 수행하는 비영리기관이어야 합니다.",
        )]
        exclusions = [entry(text, "EXCLUSION") for text in (
            "국가연구개발사업에 참여제한 중인 기관은 신청이 불가합니다.",
            "보고서 제출 등 의무사항을 불이행한 경우 제외될 수 있습니다.",
            "기존 지원 과제와 유사한 경우 제외될 수 있습니다.",
            "해당사업의 요건을 충족하지 못한 경우 제외될 수 있습니다.",
        )]
        references = [entry(text, scope="일반 유형 / DX 유형") for text in (
            "세부과제 주관기관은 국내 공급기업 또는 수요기업이어야 합니다.",
            "세부과제 공동기관은 국내 기업, 연구기관, 대학 등이 될 수 있습니다.",
        )]
        data["participationGuide"] = dict(conditions=[], rules=[], variants=[], rewriteStatus="READY", categories=[
            dict(code="COMPANY_REQUIREMENTS", label="신청 자격", rows=[
                dict(code="BUSINESS_FORM", label="신청 주체", status="STATED", entries=applicants),
                dict(code="SECTOR", label="업종", status="STATED", entries=references),
                dict(code="CREDIT", label="신용", status="STATED", entries=exclusions),
            ])])
        h.states[1] = data
        await h.open(analysis_tab=False)
        region = h.page.get_by_role("region", name="신청 자격", exact=True)
        await expect(region.locator(".participation-guide__main")).to_have_count(9)
        await expect(region.locator(".participation-guide__unscoped")).to_have_count(0)
        await expect(region.locator(".participation-guide__exclusions .participation-guide__main")).to_have_count(4)
        await expect(region.locator(".participation-guide__program")).to_have_count(2)
        for width in (1440, 390, 320):
            await h.page.set_viewport_size(dict(width=width, height=1100))
            await assert_responsive_condition_groups(region, width)
            await region.screenshot(path=str(OUT / f"mixed-recruitment-{width}.png"))
        assert not h.errors and not h.unexpected, (h.errors, h.unexpected)
    finally:
        await h.close()


async def business_scope_absence_and_uncertainty(browser):
    for case, scope, variants in [
        ("no-division", None, []),
        ("cached-description", "실제 사업·과제유형(명시공통='공통')", []),
        ("numbered-section", "아. 세부과제 지원유형", []),
        ("generic-variant", None, [dict(name="2. 사업 유형", description="구역 제목")]),
        ("explicit-review", "확인 필요", []),
        ("declared-types", None, [dict(name="유형1", description="일반형"), dict(name="유형2", description="성장형")]),
    ]:
        h = await summary.refresh.Harness(browser).start()
        try:
            data = summary.ready()
            text = "창업도시 조성 프로젝트를 추진하는 광역자치단체(시·도)를 모집합니다."
            data["participationGuide"] = dict(conditions=[], rules=[], variants=variants, rewriteStatus="READY", categories=[
                dict(code="COMPANY_REQUIREMENTS", label="신청 자격", rows=[
                    dict(code="BUSINESS_FORM", label="신청 주체", status="STATED", entries=[entry(text, scope=scope, audience="광역자치단체")])])])
            h.states[1] = data
            await h.open(analysis_tab=False)
            region = h.page.get_by_role("region", name="신청 자격", exact=True)
            for width in (1440, 390, 320):
                await h.page.set_viewport_size(dict(width=width, height=1100))
                await assert_responsive_condition_groups(region, width)
                await expect(region.locator(".participation-guide__business-context")).to_have_count(0)
                await expect(region.locator(".participation-guide__main")).to_have_text(text)
                await expect(region.locator(".participation-guide__program:visible")).to_have_count(0)
                await expect(region.locator(".participation-guide__filter")).to_have_count(0)
                await region.scroll_into_view_if_needed()
                await region.screenshot(path=str(OUT / f"scope-{case}-{width}.png"))
            await region.locator(".participation-guide__condition-toggle").press("Enter")
            await assert_attachment_link(region)
            await h.stopped()
            assert not h.errors and not h.unexpected, (h.errors, h.unexpected)
        finally:
            await h.close()


async def exclusions_only(browser):
    h = await summary.refresh.Harness(browser).start()
    try:
        data = summary.ready()
        value = entry("휴업 중인 기업은 지원에서 제외됩니다.", "EXCLUSION", scope="상위 구역")
        data["participationGuide"] = dict(conditions=[], rules=[], variants=[], rewriteStatus="READY",
            categories=[dict(code="COMPANY_REQUIREMENTS", label="신청 자격", rows=[
                dict(code="CREDIT", label="신용", status="STATED", entries=[value])])])
        h.states[1] = data
        await h.open(analysis_tab=False)
        region = h.page.get_by_role("region", name="신청 자격", exact=True)
        await expect(region.locator(".participation-guide__group-heading h4")).to_have_text(["지원 제외 대상"])
        await expect(region.locator("[data-criterion]")).to_have_count(0)
        await expect(region.locator(".participation-guide__business-context")).to_have_count(0)
        await expect(region.get_by_text("정리된 신청 조건을 찾지 못했습니다.")).to_have_count(0)
        await region.locator(".participation-guide__condition-toggle").press("Enter")
        await assert_attachment_link(region)
        for width in (900, 390, 320):
            await h.page.set_viewport_size(dict(width=width, height=1000))
            await assert_responsive_condition_groups(region, width)
        await h.stopped()
        assert not h.errors and not h.unexpected, (h.errors, h.unexpected)
    finally:
        await h.close()


async def applicant_categories(browser):
    h = await summary.refresh.Harness(browser).start()
    try:
        labels = ["협회·단체", "연구기관", "기업지원기관"]
        values = [entry(f"{label}의 자격 조건을 충족해야 합니다.", audience=label,
                        scope="실제 지원사업" if i == 1 else None,
                        quote=f"{label}\t원문의 신청 자격 조건") for i, label in enumerate(labels)]
        data = summary.ready()
        data["participationGuide"] = dict(conditions=[], rules=[], variants=[], rewriteStatus="READY", categories=[
            dict(code="COMPANY_REQUIREMENTS", label="신청 자격", rows=[
                dict(code="BUSINESS_FORM", label="신청 주체", status="STATED", entries=values)])])
        h.states[1] = data
        await h.open(analysis_tab=False)
        region = h.page.get_by_role("region", name="신청 자격", exact=True)
        await expect(region.locator(".participation-guide__audience")).to_have_text(labels)
        await expect(region.locator(".participation-guide__applicant .participation-guide__context-label")).to_have_text(["신청 구분"] * 3)
        await expect(region.locator(".participation-guide__program")).to_have_text("실제 지원사업")
        await expect(region.locator(".participation-guide__filter, .participation-guide__unscoped")).to_have_count(0)
        for width in (1440, 768, 390, 320):
            await h.page.set_viewport_size(dict(width=width, height=1100))
            await assert_responsive_condition_groups(region, width)
            await region.screenshot(path=str(OUT / f"applicant-categories-{width}.png"))
        await region.locator(".participation-guide__condition-toggle").last.press("Enter")
        await assert_attachment_link(region)
        await expect(region.locator(".participation-guide__audience")).to_have_text(labels)
        assert not h.errors and not h.unexpected, (h.errors, h.unexpected)
    finally:
        await h.close()


async def parent_explanations(browser):
    h = await summary.refresh.Harness(browser).start()
    try:
        main = "공급망안정품목 또는 전략물자를 생산하는 중소·중견기업이 신청할 수 있습니다."
        explanations = ["공급망안정품목은 소부장특별법에 따라 선정된 품목입니다.",
                        "전략물자는 대외무역법에 따라 지정·고시되는 품목입니다.",
                        "공급망안정품목 해당 여부는 경제안보품목위원회의 확인서로 확인합니다."]
        parent = entry(main)
        parent['rule']['details'] = explanations
        parent['rule']['sources'][0]['excerpt'] = main + "\n" + "\n".join(explanations)
        data = summary.ready()
        data['participationGuide'] = guide()
        data['participationGuide']['categories'][0]['rows'] = [
            dict(code='SECTOR', label='업종', status='STATED', entries=[parent]),
            dict(code='BUSINESS_AGE', label='업력', status='STATED', entries=[entry(AGE)]),
            dict(code='CREDIT', label='신용', status='STATED', entries=[entry('국세 체납기업은 지원에서 제외됩니다.', 'EXCLUSION')])]
        h.states[1] = data
        await h.open(analysis_tab=False)
        region = h.page.get_by_role('region', name='신청 자격', exact=True)
        await expect(region.locator('.participation-guide__main')).to_have_count(3)
        await expect(region.locator('[data-criterion="IP"], [data-criterion="EXPERIENCE"]')).to_have_count(0)
        rule = region.locator('[data-criterion="SECTOR"] .participation-guide__rule')
        await expect(rule.locator('.participation-guide__group-count')).to_have_count(0)
        await expect(rule.locator('.participation-guide__notes')).to_be_hidden()
        button = rule.locator('button.participation-guide__condition-toggle')
        await button.press('Enter')
        await expect(rule.locator('.participation-guide__notes li')).to_have_text(explanations)
        await expect(rule.locator('.participation-guide__notes')).to_be_visible()
        await assert_attachment_link(rule)
        await expect(rule.locator('.business-summary__evidence-file')).to_be_visible()
        await expect(region.locator('.participation-guide__exclusions .participation-guide__main')).to_have_count(1)
        for width in (1440, 768, 390, 320):
            await h.page.set_viewport_size(dict(width=width, height=1000))
            await assert_responsive_condition_groups(region, width)
            left, right = await rule.locator('.participation-guide__details').evaluate(
                'el => Array.from(el.children, n => n.getBoundingClientRect())')
            if width == 1440:
                assert left['right'] <= right['left'] and abs(left['width'] - right['width']) <= 1
            if width <= 390:
                assert left['bottom'] <= right['top']
        await button.press('Space')
        await expect(rule.locator('.participation-guide__notes')).to_be_hidden()
        assert not h.errors and not h.unexpected, (h.errors, h.unexpected)
    finally:
        await h.close()


async def long_detail_notes(browser):
    h = await summary.refresh.Harness(browser).start()
    try:
        notes = ["자격요건(하나 이상 충족): 전문자격 보유; 관련 분야 학위 보유; 또는 관련 기관에서 5년 이상 근무",
                 "* 별도 상근 인력이 있으면 겸직할 수 있습니다."]
        data = summary.ready()
        data['participationGuide'] = guide()
        data['participationGuide']['categories'][0]['rows'] = [dict(
            code='EXPERIENCE', label='실적·수행 역량', status='STATED',
            entries=[entry('담당자는 다음 자격 중 하나 이상을 충족해야 합니다.', scope='공통', notes=notes)])]
        h.states[1] = data
        await h.open(analysis_tab=False)
        region = h.page.get_by_role('region', name='신청 자격', exact=True)
        rule = region.locator('.participation-guide__rule')
        await rule.locator('.participation-guide__condition-toggle').press('Enter')
        await expect(rule.locator('.participation-guide__notes li')).to_have_count(2)
        await expect(rule.locator('.participation-guide__note-line')).to_have_text([
            '자격요건(하나 이상 충족): 전문자격 보유;', '관련 분야 학위 보유;',
            '또는 관련 기관에서 5년 이상 근무', '별도 상근 인력이 있으면 겸직할 수 있습니다.'])
        await expect(rule.locator('.participation-guide__applicant')).to_have_count(0)
        await expect(rule.locator('.participation-guide__business-context')).to_contain_text('전체 사업 공통')
        for width in (1440, 768, 390, 320):
            await h.page.set_viewport_size(dict(width=width, height=1000))
            await assert_responsive_condition_groups(region, width)
            assert await rule.locator('.participation-guide__note-line').evaluate_all("""elements =>
                elements.every((element, index) => index === 0 ||
                    element.getBoundingClientRect().top > elements[index - 1].getBoundingClientRect().top)
            """)
        assert not h.errors and not h.unexpected, (h.errors, h.unexpected)
    finally:
        await h.close()


async def equivalent_pdf(browser):
    h = await summary.refresh.Harness(browser).start()
    try:
        data = summary.ready()
        pdf = dict(fileName='공고.pdf', downloadUrl='https://example.org/export.pdf', location='3쪽')
        data['attachments'] = [dict(fileName='공고.' + ext, fileExtension=ext, parseStatus='COMPLETED',
                                    downloadUrl='https://example.org/export.' + ext, fileSize=350)
                               for ext in ('hwpx', 'pdf')]
        value = entry('참여기업은 중소기업이어야 합니다.')
        source = value['rule']['sources'][0]
        source.update(origin='ATTACHMENT', attachmentName='공고.hwpx', location='변환본 5쪽', preferredPdf=pdf)
        value['rule']['sources'].append(dict(source, attachmentName='공고.pdf', location='3쪽', preferredPdf=None))
        data['participationGuide'] = dict(rewriteStatus='READY', categories=[dict(
            code='COMPANY_REQUIREMENTS', rows=[dict(code='EXPERIENCE', entries=[value])])])
        h.states[1] = data
        await h.open(analysis_tab=False)
        group = h.page.locator('[data-criterion="EXPERIENCE"]')
        await group.locator('.participation-guide__condition-toggle').press('Enter')
        await assert_attachment_link(group, pdf['downloadUrl'])
        await expect(group.locator('.business-summary__evidence-icon span')).to_have_text('PDF')
        await expect(group.locator('.business-summary__evidence-location')).to_have_text('3쪽')
        await group.get_by_label('원문 선택', exact=True).select_option('0')
        await assert_attachment_link(group, 'https://example.org/export.hwpx')
        await expect(group.locator('.business-summary__evidence-location')).to_have_text('5쪽')
    finally:
        await h.close()


async def evidence_page_numbers(browser):
    h = await summary.refresh.Harness(browser).start()
    try:
        data = summary.ready()
        name = 'AI Co-Scientist Challenge Korea 2027 경진대회 공고.hwpx'
        data['attachments'].append(dict(fileName=name, fileExtension='hwpx', fileSize=124,
                                        parseStatus='COMPLETED', downloadUrl='https://example.org/other.hwpx'))
        data['attachments'].append(dict(fileName=name, fileExtension='hwpx', fileSize=512,
                                        parseStatus='COMPLETED', downloadUrl='https://example.org/notice.hwpx'))
        first = entry('트랙1 팀 대표는 신진연구자 또는 이공계 학사·석사·박사여야 합니다.',
                      scope='Track 1', audience='팀 대표', notes=['신진연구자는 박사학위를 취득한 지 7년 이내인 사람입니다.'])
        second = entry('Track 2 참가팀은 검토·검증 가능한 연구 결과물을 내야 합니다.', scope='Track 2')
        for item, location in [(first, '변환본 5쪽 · 표의 2행'), (second, None)]:
            item['rule']['sources'][0].update(origin='ATTACHMENT', attachmentName=name,
                                              sectionTitle='□ 우대사항(가점 항목당 2점, 최대 6점 가점 부여)', location=location)
        first['rule']['sources'][0].update(attachmentUrl='https://example.org/notice.hwpx')
        second['rule']['sources'][0].update(attachmentUrl='https://example.org/other.hwpx', excerpt='□ (참가 대상) 원문 전체 내용')
        data['participationGuide'] = dict(rewriteStatus='READY', categories=[dict(
            code='COMPANY_REQUIREMENTS', rows=[dict(code='EXPERIENCE', entries=[first, second])])])
        h.states[1] = data
        await h.open(analysis_tab=False)
        group = h.page.locator('[data-criterion="EXPERIENCE"]')
        toggles = group.locator('.participation-guide__condition-toggle')
        await expect(toggles).to_have_count(2)
        for toggle in await toggles.all():
            await toggle.press('Enter')
        await expect(group.locator('.participation-guide__number')).to_have_text(['01', '02'])
        await expect(group.locator('.business-summary__evidence-file > strong')).to_have_text(['원문 근거', '원문 근거'])
        await expect(group.locator('.participation-guide__notes b')).to_have_text('7년 이내')
        await expect(group.locator('blockquote, summary')).to_have_count(0)
        await expect(group).not_to_contain_text('원문 발췌')
        await expect(group.locator('.business-summary__evidence-info .business-summary__evidence-location')).to_have_text(['5쪽', '쪽수를 찾지 못했어요'])
        await expect(group.locator('.business-summary__evidence-location + b')).to_have_count(2)
        await expect(group.locator('.business-summary__evidence-location svg[aria-hidden="true"]')).to_have_count(1)
        await expect(group).not_to_contain_text('□ 우대사항')
        await expect(group).not_to_contain_text('표의 2행')
        await expect(group.locator('.business-summary__conditions-empty')).to_have_text('별도로 표시할 세부 설명이 없어요.')
        await expect(group.locator('.business-summary__evidence-icon span')).to_have_text(['HWPX', 'HWPX'])
        cards = group.locator('.business-summary__evidence-file')
        await assert_attachment_link(cards.first, 'https://example.org/notice.hwpx')
        await assert_attachment_link(cards.last, 'https://example.org/other.hwpx')
        await expect(cards.last).not_to_contain_text('원문 전체 내용')
        OUT.mkdir(parents=True, exist_ok=True)
        for width in (1440, 1120, 768, 390, 320):
            await h.page.set_viewport_size(dict(width=width, height=1300))
            await assert_responsive_condition_groups(group, width)
            await group.screenshot(path=str(OUT / f'qualification-evidence-{width}.png'))
        assert not h.errors and not h.unexpected, (h.errors, h.unexpected)
    finally:
        await h.close()


async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch(channel="msedge", headless=True)
        try:
            await evidence_page_numbers(browser)
            await equivalent_pdf(browser)
            await applicant_categories(browser)
            await parent_explanations(browser)
            await long_detail_notes(browser)
            await check(browser)
            await legacy_categories(browser)
            await exclusions_only(browser)
            await cached_business_labels(browser)
            await mixed_recruitment_scopes(browser)
            await business_scope_absence_and_uncertainty(browser)
            await source_only_states(browser)
            await server_text_and_exact_duplicates(browser)
            await selected_program_retains_common_conditions(browser)
            await disappearing_program_filter_restores_all_conditions(browser)
        finally:
            await browser.close()
    print("PASS seven server-owned fields; row evidence retained with no standalone card; empty/failed/pending states; exact duplicate citations; escaped text; paired explanation and evidence panels; grouped numbering; no empty scope badge; keyboard; four widths; filters without API calls; terminal polling stopped.")


asyncio.run(main())
