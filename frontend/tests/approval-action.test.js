import test from 'node:test';
import assert from 'node:assert/strict';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { createServer } from 'vite';

test('approval controls remain discoverable and enforce the server review and explicit confirmation', async t => {
  const server = await createServer({ configFile: false, server: { middlewareMode: true } });
  try {
    const { default: ApprovalAction } = await server.ssrLoadModule('/src/features/requirements/ApprovalAction.jsx');
    function render(changes = {}) {
      return renderToStaticMarkup(React.createElement(ApprovalAction, {
        version: 4, review: { can_approve: true, approval: null }, confirmed: false,
        disabled: false, editing: false, onConfirm() {}, onApprove() {}, ...changes,
      }));
    }
    function button(markup) {
      const match = markup.match(/<button\b([^>]*)>(.*?)<\/button>/);
      assert.ok(match, 'the approval button must stay visible');
      return { disabled: match[1].includes('disabled=""'), text: match[2] };
    }
    await t.test('a blocked draft shows a disabled approval button and next steps', () => {
      const markup = render({ review: { can_approve: false, approval: null }, confirmed: true });
      assert.equal(button(markup).disabled, true);
      assert.match(markup, /보완 항목/);
      assert.match(markup, /인터뷰/);
      assert.match(markup, /편집/);
      assert.match(markup, /type="checkbox" disabled=""/);
    });
    await t.test('a ready draft requires explicit confirmation of its displayed version', () => {
      assert.deepEqual(button(render()), { disabled: true, text: '이 버전 승인하고 코드 생성 요청' });
      assert.doesNotMatch(render(), /checked=""/);
      assert.equal(button(render({ confirmed: true })).disabled, false);
      assert.match(render(), /v4의 요구사항/);
    });
    await t.test('busy and editing states keep controls visible but disabled', () => {
      for (const changes of [{ disabled: true }, { editing: true }]) {
        const markup = render({ confirmed: true, ...changes });
        assert.equal(button(markup).disabled, true);
        assert.match(markup, /type="checkbox" disabled=""/);
      }
      assert.match(render({ editing: true }), /편집을 저장하거나 닫은 뒤/);
    });
    await t.test('an approved version cannot submit another approval', () => {
      const markup = render({ confirmed: true, review: { can_approve: false, approval: { version: 4 } } });
      assert.deepEqual(button(markup), { disabled: true, text: 'v4 승인됨' });
    });
  } finally { await server.close(); }
});
