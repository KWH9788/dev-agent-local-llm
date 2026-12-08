"""Exercise the generated app and the reviewed direct-observation panel."""
import os
import zipfile

from playwright.sync_api import expect, sync_playwright


with sync_playwright() as pw:
    browser = pw.chromium.launch()
    product = browser.new_page()
    fixed = os.environ.get('FIXED_GENERATION')
    delivery_generation = os.environ.get('DELIVERY_GENERATION')
    broken = os.environ.get('PREVIEW_BROKEN') == '1'
    page = product
    if fixed:
        product.goto(os.environ['PRODUCT_URL'] + '/projects')
        product.get_by_role('article', name='Synthetic preview feedback').get_by_role(
            'button', name='대화 열기').click()
        product.get_by_role('button', name='생성·검사', exact=True).click()
        product.get_by_role('button', name='미리보기 열기', exact=True).click()
        with product.expect_popup() as preview:
            product.get_by_role('link', name='미리보기 열기', exact=True).click()
        page = preview.value
        page.wait_for_load_state('load')
    else:
        response = page.goto(os.environ['PREVIEW_URL'])
        assert response.status == 200

    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    expect(page.get_by_label('Value', exact=True)).to_have_text('0')
    if broken:
        page.get_by_label('Amount', exact=True).fill('2')
    page.get_by_role('button', name='Add', exact=True).click()
    expect(page.get_by_label('Value', exact=True)).to_have_text('0' if broken else '1')
    page.get_by_role('button', name='Reset', exact=True).click()
    expect(page.get_by_label('Value', exact=True)).to_have_text('0')
    assert not errors, errors

    if fixed:
        product.get_by_role('button', name='확인 항목 ▸').click()
        panel = product.get_by_role('complementary', name='확인 항목')
        bounds = panel.bounding_box()
        corner = panel.get_by_role('button', name='왼쪽 모서리에서 패널 크기 조절', exact=False).bounding_box()
        x, y = corner['x'] + corner['width']/2, corner['y'] + corner['height']/2
        product.mouse.move(x, y)
        product.mouse.down()
        product.mouse.move(x - 48, y + 24, steps=6)
        product.mouse.up()
        resized = panel.bounding_box()
        assert resized['width'] > bounds['width'] + 40
        assert resized['height'] > bounds['height'] + 16
        panel.get_by_role('button', name='확인 항목 접기').click()
        panel.get_by_role('button', name='확인 항목 ▸').click()
        assert panel.bounding_box() == resized
        expect(panel.get_by_role('button', name='최종 승인', exact=True)).to_have_count(0)
        choices = panel.get_by_label('직접 확인 결과')
        expect(choices).to_have_count(3)
        for choice in choices.all():
            expect(choice).to_have_value('unchecked')
        with product.expect_response(lambda response: '/delivery/observations/' in response.url
                                     and response.request.method == 'PUT') as response:
            choices.first.select_option('passed')
        assert response.value.ok, response.value.text()
        expect(choices.first).to_have_value('passed')
    if delivery_generation:
        product.goto(os.environ['PRODUCT_URL'] + '/projects')
        product.get_by_role('article', name=os.environ['DELIVERY_PROJECT']).get_by_role(
            'button', name='대화 열기').click()
        product.get_by_role('button', name='생성·검사', exact=True).click()
        product.get_by_role('button', name='미리보기 열기', exact=True).click()
        product.get_by_role('button', name='납품 검토', exact=True).click()
        review = product.get_by_role('dialog', name='납품 검토')
        approve = review.get_by_role('button', name='이 생성본 납품 승인')
        expect(review.get_by_text(f'생성본 {delivery_generation[:8]}', exact=False)).to_be_visible()
        expect(review.get_by_text('자동 검사 통과')).to_be_visible()
        expect(approve).to_be_disabled()
        expect(review.get_by_role('link', name='ZIP 다운로드')).to_have_count(0)
        review.get_by_role('button', name='검사 기록 보기').click()
        expect(product.get_by_text(f'검사 대상 생성본 {delivery_generation[:8]}')).to_be_visible()
        expect(product.get_by_text('검사 방식 · 독립 Chromium 브라우저')).to_be_visible()
        product.get_by_role('button', name='미리보기', exact=True).click()
        product.get_by_role('button', name='납품 검토', exact=True).click()
        review.get_by_role('button', name='확인 항목으로 돌아가기').click()
        choices = product.get_by_label('직접 확인 결과')
        expect(choices).to_have_count(3)
        for choice in choices.all():
            expect(choice).to_be_enabled()
            if choice.input_value() != 'passed':
                with product.expect_response(lambda response: '/delivery/observations/' in response.url
                                             and response.request.method == 'PUT') as response:
                    choice.select_option('passed')
                assert response.value.ok, response.value.text()
            expect(choice).to_be_enabled()
            expect(choice).to_have_value('passed')
        product.get_by_role('button', name='납품 검토', exact=True).click()
        expect(approve).to_be_disabled()
        notes = review.get_by_role('textbox', name='확인 메모')
        for note in notes.all():
            note.fill('합성 브라우저 통합 검사에서 확인한 결과')
        expect(approve).to_be_enabled()
        notes.last.press('Enter')
        expect(approve).to_be_enabled()
        expect(review.get_by_role('link', name='ZIP 다운로드')).to_have_count(0)
        with product.expect_response(lambda response: response.url.endswith('/delivery/approval')
                                     and response.request.method == 'POST') as response:
            approve.click()
        assert response.value.ok, response.value.text()
        expect(review.get_by_role('status')).to_have_text('납품 승인 완료')
        with product.expect_download() as download:
            review.get_by_role('link', name='ZIP 다운로드').click()
        assert download.value.suggested_filename == f'app-{delivery_generation}.zip'
        with zipfile.ZipFile(download.value.path()) as archive:
            assert {'manifest.json', 'requirements.json', 'verification.json', 'approval.json'} <= set(archive.namelist())
    browser.close()
