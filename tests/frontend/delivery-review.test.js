import test from 'node:test';
import assert from 'node:assert/strict';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { createServer } from 'vite';

test('delivery review requires current verification and observations from the active preview', async () => {
  const server = await createServer({ configFile: false, server: { middlewareMode: true, hmr: false } });
  try {
    const { deliveryBlocker } = await server.ssrLoadModule('/src/engines/qa/delivery/DeliveryReview.jsx');
    const state = { verification_id: 'verified' };
    const preview = { id: 'current', status: 'ready', requests: 1 };
    const observation = { preview_id: preview.id, result: 'passed', note: '실제 표시 결과 확인' };
    assert.equal(deliveryBlocker(state, preview, [observation]), '');
    assert.match(deliveryBlocker({ blockers: ['검사 보류'] }, preview, [observation]), /검사 보류/);
    assert.match(deliveryBlocker(state, { ...preview, requests: 0 }, [observation]), /미리보기를 열어/);
    assert.match(deliveryBlocker(state, preview, [{ ...observation, preview_id: 'expired' }]), /모든 항목/);
    assert.match(deliveryBlocker(state, preview, [{ ...observation, result: 'failed' }]), /모든 항목/);
    assert.match(deliveryBlocker(state, preview, [{ ...observation, note: ' ' }]), /메모/);
  } finally {
    await server.close();
  }
});

test('a fresh preview prompts for a new observation even when an earlier session passed', async () => {
  const server = await createServer({ configFile: false, server: { middlewareMode: true, hmr: false } });
  try {
    const { default: PreviewPanel } = await server.ssrLoadModule('/src/engines/qa/delivery/PreviewPanel.jsx');
    const render = previewId => renderToStaticMarkup(React.createElement(PreviewPanel, {
      open: true,
      preview: { id: 'fresh', status: 'ready', requests: 1 },
      state: {
        scenarios: { example: { steps: ['목록 확인'], expected: '최근 저장 항목이 표시됩니다.' } },
        observations: [{ scenario_id: 'example', preview_id: previewId, result: 'passed' }],
      },
    }));
    assert.match(render('expired'), /<option value="unchecked" selected="">/);
    assert.match(render('fresh'), /<option value="passed" selected="">/);
    const { default: PreviewResults } = await server.ssrLoadModule('/src/engines/qa/delivery/PreviewResults.jsx');
    const status = renderToStaticMarkup(React.createElement(PreviewResults, {
      scenarios: [], feedback: [{ id: 'feedback', generation_id: 'current', run_id: 'abc',
        kind: 'defect', verification_status: 'paused', note: 'problem' }],
    }));
    assert.match(status, /일시정지/);
    assert.match(status, /href="\/qa-next\?run=abc"/);
  } finally {
    await server.close();
  }
});
