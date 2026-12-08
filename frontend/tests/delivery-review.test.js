import test from 'node:test';
import assert from 'node:assert/strict';
import { createServer } from 'vite';

test('delivery review requires current verification and observations from the active preview', async () => {
  const server = await createServer({ configFile: false, server: { middlewareMode: true, hmr: false } });
  try {
    const { deliveryBlocker } = await server.ssrLoadModule('/src/features/delivery/DeliveryReview.jsx');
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
