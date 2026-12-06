"""Check chat recovery, draft versions and one-click approved generation via Chromium."""

import os
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright


base = os.environ['PRODUCT_URL']
title = 'Research screen flow'
initial = '팀원의 업무 목록을 보여 주세요. 타인의 업무는 접근을 거부하고 오류에는 다시 시도를 안내하세요.'
revision = '내 업무 목록의 항목에는 **업무 제목**과 상태를 보여 주세요.'


def submit(page, path, action):
    with page.expect_response(lambda response: response.url == base + path
                              and response.request.method == 'POST') as recorded:
        action.click()
    assert recorded.value.ok, recorded.value.text()
    return recorded.value.json()


with sync_playwright() as playwright:
    browser = playwright.chromium.launch()
    page = browser.new_page()
    page.goto(base + '/projects')
    page.get_by_role('button', name='새 채팅', exact=True).click()
    page.get_by_label('프로젝트 이름').fill(title)
    project = submit(page, '/api/projects', page.get_by_role('button', name='채팅 시작'))
    project_path = f"/api/projects/{project['id']}"
    chat = page.get_by_label('메시지')
    send = page.get_by_role('button', name='보내기', exact=True)
    analyze = page.get_by_role('button', name='지금까지 정리하기')

    chat.fill(initial)
    turn = submit(page, project_path + '/interview/turns', send)
    assert turn['status'] == 'completed', turn
    page.get_by_role('button', name='채팅 목록').click()
    card = page.get_by_role('article', name=title)
    expect(card.locator('.muted')).to_have_text(turn['answer'][:160].strip())
    expect(card.get_by_role('button')).to_have_count(1)
    expect(page.get_by_role('link', name='서비스 상황판')).to_have_count(0)
    card.get_by_role('button', name='대화 열기').click()
    history = page.request.get(base + project_path + '/interview').json()
    assert history['project']['id'] == project['id'] and history['turns'][0] == turn
    expect(page.get_by_text(initial, exact=True)).to_be_visible()
    first = submit(page, project_path + '/requirements', analyze)
    expect(page.get_by_role('heading', name='요구사항 분석 · v1')).to_be_visible()
    expect(chat).to_have_count(0)
    expect(page.get_by_role('heading', name='요구사항 분석 · v1')).to_be_visible()
    item = page.locator('details.analysis-card').first
    item.locator('summary').click()
    item.get_by_role('button', name='이 내용 수정').click()
    page.get_by_label('바꿀 문장').fill('저장하지 않을 문장')
    page.get_by_role('button', name='취소', exact=True).click()
    expect(item.locator('summary')).to_be_focused()
    assert page.request.get(base + project_path + '/requirements/' + first['id']).json() == first
    assert page.request.get(base + project_path + '/interview').json()['turns'] == history['turns']
    item.get_by_role('button', name='이 내용 수정').click()
    expect(page.get_by_label('바꿀 문장')).to_have_value('')
    page.get_by_role('button', name='취소', exact=True).click()


    page.get_by_role('button', name='대화', exact=True).click()
    chat.fill(revision)
    assert submit(page, project_path + '/interview/turns', send)['status'] == 'completed'
    expect(page.locator('.message.user').last.locator('.markdown strong')).to_have_text('업무 제목')
    second = submit(page, project_path + '/requirements', analyze)
    assert second['id'] != first['id'] and second['version'] == 2
    assert second['source_turns'][-1]['content'] == revision
    expect(page.get_by_role('heading', name='요구사항 분석 · v2')).to_be_visible()
    versions = page.get_by_role('navigation', name='분석 버전 페이지')
    def choose_version(version):
        versions.get_by_role('button', name=f'버전 {version}', exact=True).click()
        expect(page.get_by_role('heading', name=f'요구사항 분석 · v{version}', exact=True)).to_be_focused()
        expect(versions.get_by_role('button', name=f'버전 {version}', exact=True)).to_have_attribute('aria-current', 'page')

    choose_version(1)
    expect(page.get_by_text('이전 분석 기록', exact=True)).to_be_visible()
    expect(page.get_by_role('button', name='이 버전 승인하고 코드 생성 요청')).to_have_count(0)
    choose_version(2)
    expect(page.get_by_role('heading', name='요구사항 분석 · v2')).to_be_visible()

    generation_path = project_path + '/generations'
    payload = {'request_id': str(uuid4()), 'document_id': second['id'], 'version': second['version']}
    assert page.request.post(base + generation_path, data=payload).status == 409
    assert page.request.get(base + generation_path).json()['generations'] == []
    generate = page.get_by_role('button', name='이 버전 승인하고 코드 생성 요청')
    expect(generate).to_be_enabled()
    generation = submit(page, generation_path, generate)
    review = page.request.get(base + project_path + '/requirements/' + second['id'] + '/review').json()
    assert review['approval']['document_id'] == generation['document_id'] == second['id']
    assert review['approval']['version'] == generation['document_version'] == second['version']
    assert len(page.request.get(base + generation_path).json()['generations']) == 1
    expect(page.get_by_role('heading', name='앱을 미리보기로 열 수 있어요', exact=True)).to_be_visible()
    expect(page.get_by_role('heading', name='요구사항 분석')).to_have_count(0)
    expect(page.get_by_text(f"승인 문서 v2 · 생성본 {generation['id'][:8]}", exact=False)).to_be_visible()
    print('PASS: Chromium chat recovery, draft history, approval boundary and generation status navigation')
