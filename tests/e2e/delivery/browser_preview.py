"""Exercise the generated preview and, for a broken app, its product feedback form."""
import json
import os
from playwright.sync_api import sync_playwright,expect

with sync_playwright() as p:
    browser=p.chromium.launch()
    page=browser.new_page();errors=[]
    def open_product():
        page.goto(os.environ['PRODUCT_URL']+'/projects')
        page.get_by_role('article', name='Synthetic preview feedback').get_by_role(
            'button', name='이어서 채팅').click()
        page.get_by_role('button', name='분석 결과 보기').click()
        page.get_by_role('button', name='코드 생성·디버깅 상태 보기').click()
        expect(page.get_by_role('heading', name='코드 생성·디버깅 상태', exact=True)).to_be_visible()

    def open_preview_management():
        page.get_by_role('button',name='미리보기 열기',exact=True).click()
        expect(page.get_by_role('heading',name='웹앱 미리보기')).to_be_visible()
        page.get_by_role('button',name='확인 항목 ▸').click()
        page.get_by_role('button',name='확인 결과 보기').click()
        page.get_by_text('개선 요청',exact=True).click()

    try:
        fixed=os.environ.get('FIXED_GENERATION')
        if fixed:
            open_product()
            page.get_by_role('button',name='수정본 미리보기로 이동').click()
            product = page
            product.get_by_role('button',name='확인 항목 ▸').click()
            product.get_by_role('button',name='관리',exact=True).click()
            panel = product.get_by_role('complementary',name='확인 항목')
            with product.expect_popup() as preview:
                panel.get_by_role('link',name='새 화면에서 앱 열기').click()
            page=preview.value
            page.wait_for_load_state('load')
        else:
            response=page.goto(os.environ['PREVIEW_URL']);assert response.status==200
        page.on('pageerror',lambda error:errors.append(str(error)))
        expect(page.get_by_label('Value',exact=True)).to_have_text('0')
        broken=os.environ.get('PREVIEW_BROKEN')=='1'
        if broken:
            page.get_by_label('Amount',exact=True).fill('2')
        page.get_by_role('button',name='Add',exact=True).click()
        expect(page.get_by_label('Value',exact=True)).to_have_text('0' if broken else '1')
        page.get_by_role('button',name='Reset',exact=True).click()
        expect(page.get_by_label('Value',exact=True)).to_have_text('0')
        assert not errors,errors
        if fixed:
            bounds = panel.bounding_box()
            corner = panel.get_by_role('button',name='왼쪽 모서리에서 패널 크기 조절',exact=False).bounding_box()
            x, y = corner['x'] + corner['width']/2, corner['y'] + corner['height']/2
            product.mouse.move(x, y)
            product.mouse.down()
            product.mouse.move(x - 48, y + 24, steps=6)
            product.mouse.up()
            resized = panel.bounding_box()
            assert resized['width'] > bounds['width'] + 40
            assert resized['height'] > bounds['height'] + 16
            panel.get_by_role('button', name='접기', exact=True).click()
            panel.get_by_role('button', name='확인 항목 ▸').click()
            assert panel.bounding_box() == resized
            expect(product.get_by_text('미리보기 관리·최종 승인',exact=True)).to_have_count(0)

            approval = panel.get_by_role('region',name='최종 승인',exact=True)
            confirmation = approval.get_by_role('checkbox')
            approve = approval.get_by_role('button',name='최종 승인',exact=True)
            panel.get_by_text('확인 항목으로 돌아가기').click()
            panel.get_by_text('확인 결과 보기').click()
            expect(panel.get_by_role('button',name='미확인',exact=False)).to_have_count(3)
            expect(panel.get_by_text('개선 요청',exact=True)).to_be_visible()
            expect(confirmation).to_be_disabled()
            panel.get_by_text('확인 항목으로 돌아가기').click()
            for index in range(3):
                observation = panel.locator('.scenario-observation')
                expect(observation).to_have_count(1)
                observation.get_by_role('button',name='예상대로 동작함').click()
                expect(observation.get_by_text('저장됨 · 예상대로 동작함')).to_be_visible()
                observation.get_by_label('메모',exact=False).fill('저장 전 변경')
                observation.get_by_role('button',name='메모 저장').click()
                expect(observation.get_by_text('저장됨 · 예상대로 동작함')).to_be_visible()
                if index < 2:
                    panel.get_by_text('다음 항목',exact=True).click()
            panel.get_by_text('확인 결과 보기').click()
            expect(approve).to_be_disabled()
            confirmation.check()
            with product.expect_response(lambda response: response.url.endswith('/delivery/approval')
                                         and response.request.method == 'POST') as response:
                approve.click()
            assert response.value.ok, response.value.text()
            saved = response.value.json()
            assert saved['generation_id'] == fixed and len(saved['observations']) == 3
            assert any(row['note'] == '저장 전 변경' for row in saved['observations'])
            expect(approval.get_by_role('link',name='앱·실행 안내·검사 결과 ZIP 다운로드')).to_be_visible()
        if broken:
            open_product()
            open_preview_management()
            kind=page.get_by_label('요청 유형')
            note=page.get_by_label('발견 내용 또는 원하는 변경')
            submit=page.get_by_role('button',name='개선 요청 제출')
            kind.select_option('requirements_change')
            change='기본 Amount를 3으로 바꿔 주세요.'
            note.fill(change)
            submit.click()
            page.get_by_role('button',name='요구사항 편집·재승인으로 이동').click()
            editor=page.get_by_role('form',name='요구사항 문서 편집')
            expect(editor.get_by_text(change,exact=False)).to_be_visible()
            editor.get_by_role('button',name='편집 닫기').click()
            page.get_by_role('button', name='코드 생성·디버깅 상태 보기').click()
            open_preview_management()
            kind.select_option('defect')
            defect='Amount 2에서 Add를 누르면 Value가 0 그대로입니다.'
            note.fill(defect)
            with page.expect_response(lambda response: response.url.endswith('/delivery/feedback')
                                      and response.request.method=='POST') as response:
                submit.click()
            assert response.value.ok, response.value.text()
            report=response.value.json()
            expect(page.get_by_text(defect,exact=True)).to_be_visible()
            print(json.dumps(report))
    finally:browser.close()
if not broken:
    print('PASS: synthetic final preview displays repaired app and handles actual clicks')
