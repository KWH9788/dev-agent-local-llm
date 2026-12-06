"""Exercise the generated app and the reviewed direct-observation panel."""
import os

from playwright.sync_api import expect, sync_playwright


with sync_playwright() as pw:
    browser = pw.chromium.launch()
    product = browser.new_page()
    fixed = os.environ.get('FIXED_GENERATION')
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
    browser.close()
