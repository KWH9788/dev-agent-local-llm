import assert from 'node:assert/strict';
import test from 'node:test';
import { newRequestId } from '../../src/frontend/src/platform/shared/request-id.js';

test('private HTTP crypto without randomUUID can create request IDs', () => {
  const httpCrypto = { getRandomValues: bytes => globalThis.crypto.getRandomValues(bytes) };
  assert.equal(httpCrypto.randomUUID, undefined);
  const first = newRequestId(httpCrypto);
  assert.match(first, /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
  assert.notEqual(newRequestId(httpCrypto), first);
});
