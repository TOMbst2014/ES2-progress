"""Exercise the actual settings UI -> browser recording -> WEB-only pipeline."""
import json
from pathlib import Path
import sys
import threading
import uuid
from http.server import ThreadingHTTPServer

sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from playwright.sync_api import sync_playwright, expect
from test_web_models import ChatFixture
from app import storage
from app.browser import store, manager as browser_module
from app.browser.manager import BrowserModels
from app.launcher import LocalService

root=Path(__file__).resolve().parent.parent
run=root/'artifacts'/('web-ui-'+uuid.uuid4().hex[:8])
run.mkdir()
store.DATA=run/'connections'
storage.DB=run/'reports.sqlite3'
browser_module.MANAGER=BrowserModels(headless=True,allow_local=True)
fixture=ThreadingHTTPServer(('127.0.0.1',0),ChatFixture)
threading.Thread(target=fixture.serve_forever,daemon=True).start()
try:
    with LocalService(0) as service, sync_playwright() as p:
        browser=p.chromium.launch(channel='msedge',headless=True)
        page=browser.new_page(viewport={'width':1440,'height':1000})
        errors=[]
        page.on('pageerror',lambda error:errors.append(str(error)))
        page.goto(service.url,wait_until='networkidle')
        expect(page.locator('.avatar-small,.user-avatar,[data-action=example],#mode-select')).to_have_count(0)
        expect(page.locator('#claim-input')).to_have_value('')
        expect(page.locator('.claim-row')).to_have_count(0)
        page.locator('[data-page=settings]').click()
        expect(page.locator('#web-models-panel')).to_be_visible()
        expect(page.locator('[data-web-url]')).to_have_count(3)
        expect(page.locator('#web-site-preset')).to_have_count(0)
        for index,host in enumerate(['127.0.0.1','localhost']):
            page.fill(f'[data-web-url="{index}"]',f'http://{host}:{fixture.server_port}/chat')
            page.locator(f'[data-web-action=slot-open][data-slot="{index}"]').click()
            card=page.locator('.web-session-row').nth(index)
            expect(card.locator('[data-web-action=record]')).to_be_enabled(timeout=20000)
            card.locator('[data-web-action=record]').click()
            expect(card.locator('.web-session-state')).to_contain_text('已记录会话',timeout=30000)
        page.screenshot(path=str(root/'artifacts/web-model-settings.png'),full_page=True)
        page.locator('[data-web-action=use]').click()
        expect(page.locator('#model-source-select')).to_have_value('web')
        expect(page.locator('[data-web-select]:checked')).to_have_count(2)
        page.fill('#claim-input','The sample institute was founded in 2020.')
        page.locator('[data-action=sources-input]').click()
        page.fill('#sources-json',json.dumps([{'title':'Registry fixture','url':'https://example.org/registry','excerpt':'The sample institute was founded in the year 2020, according to the registry.'}]))
        page.locator('[data-action=save-sources]').click()
        page.locator('[data-action=analyze]').click()
        expect(page.locator('.vote-card')).to_have_count(1,timeout=45000)
        expect(page.locator('.es2-score')).to_have_text('未评分')
        expect(page.locator('#analysis-report-text')).to_contain_text('模型原始回答')
        expect(page.locator('.collection-notice')).to_be_visible()
        assert not page.locator('.alert.error').count()
        page.locator('[data-action=export]').click()
        with page.expect_download() as downloaded:page.locator('a[download]').filter(has_text='Word').click()
        downloaded.value.save_as(str(root/'artifacts/export-check.docx'))
        page.locator('[data-action=export]').click()
        page.screenshot(path=str(root/'artifacts/web-model-result.png'),full_page=True)
        page.locator('[data-page=history]').click()
        expect(page.locator('.history-card')).to_have_count(1)
        page.locator('.history-card').click()
        expect(page.locator('#model-source-select')).to_have_value('web')
        assert not errors,errors
        browser.close()
    print('WEB UI end-to-end passed: add two sites, save session, select WEB only, send original once, collect natural-language answers and unverified links, history. No JS errors.')
finally:
    browser_module.MANAGER.close()
    fixture.shutdown();fixture.server_close()
