"""Observed developer counter case from its frozen approval, not a product verifier."""
import json
import os
import re
from pathlib import Path
from playwright.sync_api import sync_playwright,expect

out=Path('/evidence');out.mkdir(exist_ok=True)
results=[]
errors=[]
with sync_playwright() as p:
    browser=p.chromium.launch()
    page=browser.new_page()
    page.on('pageerror',lambda error:errors.append(str(error)))
    page.on('console',lambda message:errors.append(message.text) if message.type=='error' else None)
    page.on('response',lambda response:errors.append(f'HTTP {response.status}: {response.url}') if response.status>=400 else None)
    try:
        response=page.goto(os.environ['PREVIEW_URL'])
        results.append({'condition':'screen and assets load','passed':response.status==200})
        results.append({'condition':'named current value output','passed':page.get_by_label('현재 값',exact=True).count()==1})
        results.append({'condition':'named increment input','passed':page.get_by_label('증가량',exact=True).count()==1})
        # The visible business label is fixed in the developer approval; no implementation ID is used.
        def value():
            named=page.get_by_label('현재 값',exact=True)
            text=(named if named.count()==1 else page.get_by_text(re.compile(r'^현재 값\s*[:：]')).first).inner_text()
            match=re.fullmatch(r'\s*(?:현재 값\s*[:：]?\s*)?(\d+)\s*',text)
            return int(match.group(1)) if match else None
        def wait_value(expected):
            try:
                named=page.get_by_label('현재 값',exact=True)
                expect(named if named.count()==1 else page.get_by_text(re.compile(r'^현재 값\s*[:：]')).first).to_have_text(
                    re.compile(r'^\s*(?:현재 값\s*[:：]?\s*)?'+str(expected)+r'\s*$'),timeout=5000)
                return True
            except AssertionError:
                return False
        named_amount=page.get_by_label('증가량',exact=True)
        amount=named_amount if named_amount.count()==1 else page.get_by_role('spinbutton')
        results.append({'condition':'initial state','passed':value()==0 and amount.input_value()=='1'})
        amount.fill('2')
        for expected in (2,4):
            page.get_by_role('button',name='더하기',exact=True).click()
            wait_value(expected)
        results.append({'condition':'two increments of 2 produce 4','passed':value()==4,'actual':value()})
        page.get_by_role('button',name='초기화',exact=True).click()
        wait_value(0)
        try:expect(amount).to_have_value('1')
        except AssertionError:pass
        results.append({'condition':'reset restores 0 and 1','passed':value()==0 and amount.input_value()=='1'})
        for text in ('0','','10','1.5'):
            page.get_by_role('button',name='초기화',exact=True).click()
            wait_value(0)
            amount.fill(text)
            page.get_by_role('button',name='더하기',exact=True).click()
            alert=page.get_by_role('alert')
            try:expect(alert).to_have_text('1~9 정수를 입력하세요')
            except AssertionError:pass
            results.append({'condition':'invalid input '+repr(text),'passed':value()==0 and alert.count()==1
                            and alert.inner_text().strip()=='1~9 정수를 입력하세요'})
        page.get_by_role('button',name='초기화',exact=True).click()
        alert=page.get_by_role('alert')
        if alert.count():
            try:expect(alert).to_be_empty()
            except AssertionError:pass
        results.append({'condition':'reset clears error','passed':not alert.count() or not alert.inner_text().strip()})
        page.screenshot(path=str(out/'screen.png'),full_page=True)
    except Exception as error:
        errors.append(str(error))
        page.screenshot(path=str(out/'failure.png'),full_page=True)
    finally:
        browser.close()
result={'passed':bool(results) and all(row['passed'] for row in results) and not errors,
        'checks':results,'browser_errors':errors}
(out/'browser.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
print(json.dumps(result,ensure_ascii=False),flush=True)
raise SystemExit(0 if result['passed'] else 1)
