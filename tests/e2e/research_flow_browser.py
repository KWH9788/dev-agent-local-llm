"""Check chat recovery, draft versions and one-click approved generation via Chromium."""

import os
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright


base = os.environ['PRODUCT_URL']
title = 'Research screen flow'
initial = '팀원의 업무 목록을 보여 주세요. 타인의 업무는 접근을 거부하고 오류에는 다시 시도를 안내하세요.'
revision = '내 업무 목록의 항목에는 업무 제목과 상태를 보여 주세요.'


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
    page.get_by_label('프로젝트 이름').fill(title)
    project = submit(page, '/api/projects', page.get_by_role('button', name='새 프로젝트 만들고 채팅 열기'))
    project_path = f"/api/projects/{project['id']}"
    chat = page.get_by_label('전달할 내용')
    send = page.get_by_role('button', name='전송', exact=True)
    analyze = page.get_by_role('button', name='새 초안 생성')

    chat.fill(initial)
    turn = submit(page, project_path + '/interview/turns', send)
    assert turn['status'] == 'completed', turn
    page.get_by_role('button', name='프로젝트 선택으로').click()
    page.get_by_role('article', name=title).get_by_role('button', name='이어서 채팅').click()
    history = page.request.get(base + project_path + '/interview').json()
    assert history['project']['id'] == project['id'] and history['turns'][0] == turn
    expect(page.get_by_text(initial, exact=True)).to_be_visible()
    first = submit(page, project_path + '/requirements', analyze)
    expect(page.get_by_role('heading', name='요구사항 분석 결과')).to_be_visible()
    expect(chat).to_have_count(0)
    expect(page.get_by_role('heading', name='요구사항 문서 v1 · 생성됨 · 승인 전')).to_be_visible()

    page.get_by_role('button', name='요구사항 챗으로 돌아가기').click()
    chat.fill(revision)
    assert submit(page, project_path + '/interview/turns', send)['status'] == 'completed'
    second = submit(page, project_path + '/requirements', analyze)
    assert second['id'] != first['id'] and second['version'] == 2
    assert second['source_turns'][-1]['content'] == revision
    expect(page.get_by_role('heading', name='요구사항 문서 v2 · 생성됨 · 승인 전')).to_be_visible()
    versions = page.get_by_label('초안 버전')
    versions.select_option(first['id'])
    expect(page.get_by_role('heading', name='요구사항 문서 v1 · 생성됨 · 승인 전')).to_be_visible()
    versions.select_option(second['id'])
    expect(page.get_by_role('heading', name='요구사항 문서 v2 · 생성됨 · 승인 전')).to_be_visible()

    generation_path = project_path + '/generations'
    payload = {'request_id': str(uuid4()), 'document_id': second['id'], 'version': second['version']}
    assert page.request.post(base + generation_path, data=payload).status == 409
    assert page.request.get(base + generation_path).json()['generations'] == []
    generate = page.get_by_role('button', name='이 요구사항으로 생성')
    expect(generate).to_be_disabled()
    page.get_by_role('checkbox', name='고객 역할의 운영자로서', exact=False).check()
    generation = submit(page, generation_path, generate)
    review = page.request.get(base + project_path + '/requirements/' + second['id'] + '/review').json()
    assert review['approval']['document_id'] == generation['document_id'] == second['id']
    assert review['approval']['version'] == generation['document_version'] == second['version']
    assert len(page.request.get(base + generation_path).json()['generations']) == 1
    expect(page.get_by_role('heading', name='코드 생성·디버깅 상태', exact=True)).to_be_visible()
    expect(page.get_by_role('heading', name='요구사항 분석 결과')).to_have_count(0)
    expect(page.get_by_text(f"생성본 {generation['id']} · 문서 v2", exact=False)).to_be_visible()
    print('PASS: Chromium chat recovery, draft history, approval boundary and generation status navigation')
