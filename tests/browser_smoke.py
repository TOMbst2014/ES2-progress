import os
from playwright.sync_api import sync_playwright, expect
BASE=os.environ.get('VERITY_TEST_URL','http://127.0.0.1:8765')
with sync_playwright() as p:
    browser=p.chromium.launch(headless=True,channel='msedge')
    page=browser.new_page(viewport={'width':1440,'height':1000})
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto(BASE,wait_until='networkidle')
    expect(page.locator('#claim-input')).to_have_value('')
    expect(page.locator('[data-action=example],#mode-select,.claim-row')).to_have_count(0)
    page.locator('[data-action=analyze]').click()
    expect(page.locator('.alert.error')).to_be_visible()
    page.locator('[data-page=settings]').click()
    expect(page.locator('#web-models-panel')).to_be_visible()
    expect(page.locator('[data-web-url]')).to_have_count(3)
    expect(page.locator('.settings-model')).to_have_count(4)
    page.locator('[data-page=experiments]').click()
    page.locator('[data-action=evaluate]').click()
    expect(page.locator('tbody tr')).to_have_count(8)
    page.locator('[data-page=workspace]').click()
    page.locator('[data-action=sources-input]').click()
    expect(page.locator('.modal')).to_be_visible()
    page.keyboard.press('Escape')
    page.select_option('#model-source-select','web')
    expect(page.locator('.web-selected-list')).to_be_visible()
    page.screenshot(path='artifacts/desktop-live-only.png',full_page=True)
    page.set_viewport_size({'width':390,'height':844})
    for route in ['workspace','settings','experiments','history','sources']:
        page.goto(BASE+'/#'+route,wait_until='networkidle')
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),route
    assert not errors,errors
    browser.close()
print('Live-only browser UI passed; no demo controls or prefilled report; mobile layout and navigation passed.')
