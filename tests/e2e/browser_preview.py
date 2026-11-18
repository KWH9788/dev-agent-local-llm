"""Synthetic delivery's user-facing preview, separate from independent product checking."""
import os
from playwright.sync_api import sync_playwright,expect

with sync_playwright() as p:
    browser=p.chromium.launch()
    page=browser.new_page();errors=[]
    page.on('pageerror',lambda error:errors.append(str(error)))
    try:
        response=page.goto(os.environ['PREVIEW_URL']);assert response.status==200
        expect(page.get_by_label('Value',exact=True)).to_have_text('0')
        page.get_by_role('button',name='Add',exact=True).click()
        expect(page.get_by_label('Value',exact=True)).to_have_text('1')
        page.get_by_role('button',name='Reset',exact=True).click()
        expect(page.get_by_label('Value',exact=True)).to_have_text('0')
        assert not errors,errors
    finally:browser.close()
print('PASS: synthetic final preview displays repaired app and handles actual clicks')
