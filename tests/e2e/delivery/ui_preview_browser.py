"""Developer regression for real preview HTML/CSS/modules, not a product UI verifier."""
import json
import os
from playwright.sync_api import sync_playwright,expect

base=os.environ['PREVIEW_URL']
with sync_playwright() as p:
    browser=p.chromium.launch()
    page=browser.new_page()
    errors=[]
    page.on('pageerror',lambda error:errors.append(str(error)))
    try:
        response=page.goto(base)
        assert response.status==200 and 'sandbox' in response.headers['content-security-policy']
        assert page.evaluate('location.origin')!=os.environ['DEVELOPMENT_ORIGIN']
        expect(page.get_by_role('heading',name='Asset transport fixture')).to_be_visible()
        value=page.get_by_label('Value',exact=True)
        expect(value).to_have_text('0')
        expect(value).to_have_css('color','rgb(17, 99, 53)')
        page.get_by_label('Amount',exact=True).fill('2')
        page.get_by_role('button',name='Add',exact=True).click()
        page.get_by_role('button',name='Add',exact=True).click()
        expect(value).to_have_text('4')
        page.get_by_label('Amount',exact=True).fill('0')
        page.get_by_role('button',name='Add',exact=True).click()
        expect(page.get_by_role('alert')).to_have_text('Invalid amount')
        expect(value).to_have_text('4')
        page.get_by_role('button',name='Reset',exact=True).click()
        expect(value).to_have_text('0')
        expect(page.get_by_label('Amount',exact=True)).to_have_value('1')
        expect(page.get_by_role('alert')).to_be_empty()
        response=page.reload()
        assert response.status==200,{'status':response.status,'body':page.content()[:2000],'page_errors':errors}
        expect(value).to_have_text('0')
        private=page.request.get(base+'/sandbox-check').json()
        assert not any(private.values()),private
        for path in ('/static/missing.js','/static/%2e%2e/app.py'):
            assert page.request.get(base+path).status in (401,404)
        assert not errors,errors
        print(json.dumps({'passed':True,'external_css':True,'nested_module':True,
                          'click_state':True,'validation':True,'reset':True,'private_files_visible':False}))
    finally:
        browser.close()
