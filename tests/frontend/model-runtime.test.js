import test from 'node:test';
import assert from 'node:assert/strict';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { createServer } from 'vite';

test('automatic preparation shows role, loading, recovery and failure without claiming inference success', async () => {
  const server = await createServer({ configFile: false, server: { middlewareMode: true } });
  try {
    const { RuntimeState } = await server.ssrLoadModule('/src/platform/models/ModelRuntime.jsx');
    const render = state => renderToStaticMarkup(React.createElement(RuntimeState, { state }));
    assert.equal(render({ mode: 'direct' }), '');
    assert.match(render({ mode: 'automatic', status: 'idle' }), /작업을 요청하면/);
    const preparing = render({ mode: 'automatic', status: 'preparing', target_role: 'code' });
    assert.match(preparing, /코드·검증 모델 준비 중/);
    assert.match(preparing, /10분/);
    assert.doesNotMatch(preparing, /생성 성공|준비됨/);
    const restoring = render({ mode: 'automatic', status: 'restoring', target_role: 'document' });
    assert.match(restoring, /인터뷰·문서 모델 복구 중/);
    assert.match(restoring, /실패한 작업을 자동 재시도하거나 성공으로 처리하지 않습니다/);
    assert.doesNotMatch(restoring, /요청한 작업을 이어갑니다/);
    assert.match(render({ mode: 'automatic', status: 'ready', active_role: 'document' }), /인터뷰·문서 모델 준비됨/);
    assert.match(render({ mode: 'automatic', status: 'unavailable' }), /확인할 수 없습니다/);
  } finally { await server.close(); }
});
