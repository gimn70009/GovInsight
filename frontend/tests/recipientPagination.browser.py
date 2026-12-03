import asyncio
import os
from pathlib import Path
from playwright.async_api import async_playwright, expect

BASE = os.getenv('DELIVERY_PREVIEW_URL', 'http://127.0.0.1:4173')
OUT = Path(os.getenv('DELIVERY_SCREENSHOT_DIR', 'frontend/dist/delivery-checks'))


def people(channel, count):
    field = 'chatId' if channel == 'telegram' else 'address'
    return [dict(name=f'담당자 {i}', enabled=True, **{field: str(1000+i) if channel == 'telegram' else f'person{i}@example.com'}) for i in range(1, count+1)]


async def main():
    settings = {
        'telegram': dict(version=0, enabled=True, botConfigured=True, updatedAt=None, recipients=people('telegram', 11)),
        'email': dict(version=0, enabled=True, configured=True, provider='GMAIL', senderAddress='sender@example.com', senderName='GovInsight', updatedAt=None, recipients=people('email', 11)),
    }
    errors = []
    reject_save = False
    OUT.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        page = await browser.new_page(viewport=dict(width=1440, height=1100))
        page.on('pageerror', lambda error: errors.append(str(error)))
        await page.add_init_script("sessionStorage.setItem('govinsight.accessToken','browser-test-placeholder')")

        async def route_api(route):
            nonlocal reject_save
            request = route.request
            path = request.url.split('/api/')[1]
            if path in ('telegram/settings', 'email/settings'):
                channel = path.split('/')[0]
                if request.method == 'PUT':
                    if reject_save:
                        reject_save = False
                        return await route.fulfill(status=409, json=dict(isSuccess=False, message='저장 충돌 테스트'))
                    payload = request.post_data_json
                    assert payload['version'] == settings[channel]['version']
                    settings[channel].update(payload)
                    settings[channel]['version'] += 1
                data = settings[channel]
            elif path.startswith('report-deliveries?'):
                data = dict(content=[], totalPages=0, totalElements=0, page=0, size=10)
            else:
                raise AssertionError('Unexpected API: ' + path)
            await route.fulfill(json=dict(isSuccess=True, data=data, message='OK'))

        await page.route('**/api/**', route_api)
        for channel, label in [('telegram', '텔레그램'), ('email', '이메일')]:
            await page.goto(BASE + '/reports')
            await page.get_by_role('tab', name=label, exact=True).click()
            panel = page.locator('#delivery-panel-' + channel)
            rows = panel.locator('.channel-recipient-row')
            nav = panel.get_by_role('navigation', name='수신자 페이지')
            await expect(rows).to_have_count(5)
            await expect(nav.get_by_role('button', name='이전 수신자 페이지')).to_be_disabled()
            await expect(panel.get_by_text('11명 선택', exact=True)).to_be_visible()
            await nav.get_by_role('button', name='다음 수신자 페이지').click()
            await expect(rows.first).to_contain_text('담당자 6')
            choice = panel.get_by_role('checkbox', name='담당자 6 수신', exact=True)
            reject_save = True
            await choice.click()
            await expect(panel.get_by_text('저장 충돌 테스트')).to_be_visible()
            await expect(choice).to_be_checked()
            await choice.click()
            await expect(choice).not_to_be_checked()
            assert not settings[channel]['recipients'][5]['enabled']
            assert settings[channel]['recipients'][0]['enabled']
            await expect(panel.get_by_text('10명 선택', exact=True)).to_be_visible()
            await panel.get_by_role('button', name='담당자 6 수정', exact=True).click()
            dialog = page.get_by_role('dialog', name='수신자 수정' if channel == 'telegram' else '이메일 수신자 수정', exact=True)
            await dialog.get_by_label('이름', exact=True).fill('수정 담당자')
            await dialog.get_by_role('button', name='저장', exact=True).click()
            await expect(dialog).not_to_be_visible()
            await expect(rows.first).to_contain_text('수정 담당자')
            assert settings[channel]['recipients'][5]['name'] == '수정 담당자'
            assert settings[channel]['recipients'][0]['name'] == '담당자 1'
            await nav.get_by_role('button', name='다음 수신자 페이지').click()
            await expect(rows).to_have_count(1)
            await expect(nav.get_by_role('button', name='다음 수신자 페이지')).to_be_disabled()
            await panel.get_by_role('button', name='담당자 11 삭제', exact=True).click()
            dialog = page.get_by_role('dialog', name='수신자 삭제', exact=True)
            await dialog.get_by_role('button', name='삭제', exact=True).click()
            await expect(dialog).not_to_be_visible()
            await expect(rows).to_have_count(5)
            await expect(nav.get_by_role('button', name='다음 수신자 페이지')).to_be_disabled()
            assert len(settings[channel]['recipients']) == 10
            await nav.get_by_role('button', name='이전 수신자 페이지').click()
            await panel.get_by_role('button', name='수신자 추가', exact=True).click()
            dialog = page.get_by_role('dialog', name='수신자 추가' if channel == 'telegram' else '이메일 수신자 추가', exact=True)
            await dialog.get_by_label('이름', exact=True).fill('새 담당자')
            await dialog.get_by_label('채팅 ID' if channel == 'telegram' else '이메일 주소', exact=True).fill('9999' if channel == 'telegram' else 'new@example.com')
            await dialog.get_by_role('button', name='저장', exact=True).click()
            await expect(dialog).not_to_be_visible()
            await expect(rows).to_have_count(5)
            await expect(rows.first).to_contain_text('담당자 1')
            await expect(nav.get_by_role('button', name='이전 수신자 페이지')).to_be_disabled()
            for _ in range(2):
                await nav.get_by_role('button', name='다음 수신자 페이지').click()
            await expect(rows).to_have_count(1)
            await expect(rows.first).to_contain_text('새 담당자')
            await expect(nav.get_by_role('button', name='다음 수신자 페이지')).to_be_disabled()
            await page.reload()
            await page.get_by_role('tab', name=label, exact=True).click()
            await nav.get_by_role('button', name='다음 수신자 페이지').click()
            await expect(panel.get_by_role('checkbox', name='수정 담당자 수신', exact=True)).not_to_be_checked()
            settings[channel]['recipients'] = people(channel, 20)
            await page.reload()
            await page.get_by_role('tab', name=label, exact=True).click()
            await expect(panel.get_by_role('button', name='수신자 추가', exact=True)).to_be_disabled()
            for _ in range(3):
                await nav.get_by_role('button', name='다음 수신자 페이지').click()
            await expect(rows).to_have_count(5)
            await expect(rows.first).to_contain_text('담당자 16')
            await panel.screenshot(path=str(OUT / f'{channel}-pagination-desktop.png'))
            await page.set_viewport_size(dict(width=390, height=844))
            await panel.screenshot(path=str(OUT / f'{channel}-pagination-mobile.png'))
            assert await page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
            await page.set_viewport_size(dict(width=1440, height=1100))
            for count in [5, 0]:
                settings[channel]['recipients'] = people(channel, count)
                await page.reload()
                await page.get_by_role('tab', name=label, exact=True).click()
                await expect(rows).to_have_count(count)
                await expect(nav).to_have_count(0)
                if count == 5:
                    await panel.get_by_role('button', name='수신자 추가', exact=True).click()
                    dialog = page.get_by_role('dialog', name='수신자 추가' if channel == 'telegram' else '이메일 수신자 추가', exact=True)
                    await dialog.get_by_label('이름', exact=True).fill('여섯 번째 담당자')
                    await dialog.get_by_label('채팅 ID' if channel == 'telegram' else '이메일 주소', exact=True).fill('9999' if channel == 'telegram' else 'new@example.com')
                    await dialog.get_by_role('button', name='저장', exact=True).click()
                    await expect(dialog).not_to_be_visible()
                    await expect(rows).to_have_count(5)
                    await expect(rows.first).to_contain_text('담당자 1')
                    await expect(nav.get_by_role('button', name='이전 수신자 페이지')).to_be_disabled()
                    if await page.locator('.toast button').count():
                        await page.locator('.toast button').click()
                    await nav.screenshot(path=str(OUT / f'{channel}-pagination-footer.png'))
                    await nav.get_by_role('button', name='다음 수신자 페이지').click()
                    await expect(rows).to_have_count(1)
                    await expect(rows.first).to_contain_text('여섯 번째 담당자')
                if count == 0:
                    await expect(panel.get_by_text('보고서를 받을 사람을 추가하세요', exact=True)).to_be_visible()
        assert not errors, errors
        await browser.close()
        print('PASS: both channels, 0/5/10/11/20 recipients, navigation, selection retention, edit target, failed-save rollback, page retention on add (5 to 6 and 10 to 11), page adjustment on delete, reload persistence, desktop/mobile layout')


asyncio.run(main())
