import test from 'node:test';
import assert from 'node:assert/strict';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { createServer } from 'vite';

test('approval controls remain discoverable and enforce the server review through the explicit approval action', async t => {
  const server = await createServer({ configFile: false, server: { middlewareMode: true } });
  try {
    const { default: ApprovalAction } = await server.ssrLoadModule('/src/engines/requirements/specification/ApprovalAction.jsx');
    function render(changes = {}) {
      return renderToStaticMarkup(React.createElement(ApprovalAction, {
        review: { can_approve: true, approval: null }, disabled: false, onApprove() {}, ...changes,
      }));
    }
    function button(markup) {
      const match = markup.match(/<button\b([^>]*)>(.*?)<\/button>/);
      assert.ok(match, 'the approval button must stay visible');
      return { disabled: match[1].includes('disabled=""'), text: match[2] };
    }
    await t.test('a blocked draft shows the approval action in a disabled state', () => {
      const markup = render({ review: { can_approve: false, approval: null } });
      assert.equal(button(markup).disabled, true);
    });
    await t.test('a ready draft provides an explicit action to approve and request code', () => {
      assert.deepEqual(button(render()), { disabled: false, text: '이 버전 승인하고 코드 생성 요청' });
    });
    await t.test('busy actions cannot submit an approval', () => {
      assert.equal(button(render({ disabled: true })).disabled, true);
    });
    await t.test('an approved version shows its status without a second approval action', () => {
      const markup = render({ review: { can_approve: false, approval: { version: 4 } } });
      assert.match(markup, /승인됨/);
      assert.doesNotMatch(markup, /<button/);
    });
  } finally { await server.close(); }
});
