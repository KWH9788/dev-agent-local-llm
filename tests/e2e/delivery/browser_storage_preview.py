"""Use the real product link and the same Chromium profile across two projects."""
import json
import os
import time
from urllib.parse import urlsplit
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright


base = os.environ['PRODUCT_URL']
projects = json.loads(os.environ['STORAGE_PROJECTS'])


with sync_playwright() as playwright:
    browser = playwright.chromium.launch()
    context = browser.new_context()
    product = context.new_page()

    def open_preview(project):
        delivery = f"{base}/api/projects/{project['project']}/generations/{project['generation']}/delivery"
        identifier = str(uuid4())
        assert product.request.post(delivery + '/previews', data={'request_id': identifier}).ok
        for _ in range(45):
            resource = product.request.get(delivery).json()
            preview = next(row for row in resource['previews'] if row['id'] == identifier)
            if preview['status'] == 'ready':
                break
            assert preview['status'] in ('queued', 'starting'), preview
            time.sleep(1)
        else:
            raise AssertionError('Storage preview worker did not become ready')
        product.goto(base + '/projects')
        product.get_by_role('article', name=project['title']).get_by_role('button', name='이어서 채팅').click()
        with product.expect_popup() as watching:
            product.get_by_role('link', name='새 화면에서 앱 열기').click()
        app = watching.value
        app.wait_for_load_state('load')
        assert app.url == f"http://{preview['hostname']}:{preview['port']}/", (app.url, preview)
        expect(app.get_by_role('heading', name='Browser list')).to_be_visible()
        return app, delivery + f'/previews/{identifier}/stop'

    try:
        first, stop_first = open_preview(projects[0])
        first_url = first.url
        first.get_by_label('Item', exact=True).fill('First project record')
        first.get_by_role('button', name='Add', exact=True).click()
        expect(first.get_by_label('Items', exact=True)).to_have_text('First project record')
        assert first.reload().ok
        expect(first.get_by_label('Items', exact=True)).to_have_text('First project record')
        first.evaluate("document.cookie = 'preview_test=first'; document.cookie = 'shared_test=first; Domain=localhost'")
        assert product.request.post(stop_first, data={}).ok
        first.close()

        second, stop_second = open_preview(projects[1])
        assert second.url != first_url
        expect(second.get_by_label('Items', exact=True)).to_be_empty()
        assert second.evaluate('window.localStorage.length') == 0
        assert 'preview_test=' not in second.evaluate('document.cookie')
        assert 'shared_test=' not in second.evaluate('document.cookie')
        unrelated = context.new_page()
        assert unrelated.goto(first_url).status == 421
        assert unrelated.goto(f'http://127.0.0.1:{urlsplit(second.url).port}/').status == 421
        unrelated.close()
        assert product.request.post(stop_second, data={}).ok
        second.close()

        reopened, stop_reopened = open_preview(projects[0])
        assert reopened.url != first_url
        expect(reopened.get_by_label('Items', exact=True)).to_be_empty()
        assert product.request.post(stop_reopened, data={}).ok
        print('PASS: native preview storage survives reload and stays isolated across projects and preview sessions')
    finally:
        browser.close()
