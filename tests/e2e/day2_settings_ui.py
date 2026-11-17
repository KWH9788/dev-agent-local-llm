"""Separate observed developer case; the failed counter remains in the evidence."""
import json
import os
from pathlib import Path
from playwright.sync_api import sync_playwright,expect

out=Path('/evidence');out.mkdir(exist_ok=True)
checks=[];errors=[]
with sync_playwright() as p:
    browser=p.chromium.launch()
    page=browser.new_page();page.set_default_timeout(10000)
    page.on('pageerror',lambda error:errors.append(str(error)))
    try:
        response=page.goto(os.environ['PREVIEW_URL'])
        assert response.status==200
        checks.append('screen')
        expect(page.get_by_role('heading',name='Untitled',exact=True)).to_be_visible()
        expect(page.get_by_role('button',name='OFF',exact=True)).to_be_visible()
        name=page.get_by_role('textbox');expect(name).to_have_value('')
        checks.append('initial state')
        page.get_by_role('button',name='OFF',exact=True).click()
        expect(page.get_by_role('button',name='ON',exact=True)).to_be_visible()
        checks.append('toggle on')
        page.get_by_role('button',name='ON',exact=True).click()
        expect(page.get_by_role('button',name='OFF',exact=True)).to_be_visible()
        checks.append('toggle off')
        name.fill('Hello');page.get_by_role('button',name='Apply',exact=True).click()
        expect(page.get_by_role('heading',name='Hello',exact=True)).to_be_visible()
        checks.append('apply name')
        page.get_by_role('button',name='OFF',exact=True).click()
        for value in ('','   '):
            name.fill(value);page.get_by_role('button',name='Apply',exact=True).click()
            expect(page.get_by_text('Enter a name',exact=True)).to_be_visible()
            expect(page.get_by_role('heading',name='Hello',exact=True)).to_be_visible()
            expect(page.get_by_role('button',name='ON',exact=True)).to_be_visible()
            checks.append('invalid name '+repr(value))
        page.get_by_role('button',name='Reset',exact=True).click()
        expect(page.get_by_role('heading',name='Untitled',exact=True)).to_be_visible()
        expect(page.get_by_role('button',name='OFF',exact=True)).to_be_visible()
        expect(name).to_have_value('')
        expect(page.get_by_text('Enter a name',exact=True)).not_to_be_visible()
        checks.append('reset')
        page.screenshot(path=str(out/'settings.png'),full_page=True)
    except Exception as error:
        errors.append(str(error));page.screenshot(path=str(out/'settings-failure.png'),full_page=True)
    finally:browser.close()
result={'passed':len(checks)==8 and not errors,'checks':checks,'errors':errors}
(out/'settings-browser.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
print(json.dumps(result,ensure_ascii=False),flush=True)
raise SystemExit(0 if result['passed'] else 1)
