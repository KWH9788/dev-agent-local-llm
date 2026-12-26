import test from 'node:test';
import assert from 'node:assert/strict';
import { removeProjectEdits } from '../../src/frontend/src/platform/shared/api.js';

test('project deletion clears all of its saved document edits and preserves other projects', () => {
  const entries = new Map([
    ['requirements-1-edit-first', 'private draft'],
    ['requirements-1-edit-second', 'private revision'],
    ['requirements-10-edit-first', 'other project'],
    ['interview-1-draft', 'handled by interview cleanup'],
  ]);
  Object.defineProperty(globalThis, 'localStorage', { configurable: true, value: {
    get length() { return entries.size; },
    key(index) { return [...entries.keys()][index] ?? null; },
    removeItem(key) { entries.delete(key); },
  } });
  try {
    removeProjectEdits(1);
    assert.deepEqual([...entries.keys()], ['requirements-10-edit-first', 'interview-1-draft']);
  } finally { delete globalThis.localStorage; }
});

test('unavailable browser storage does not prevent server-side project deletion', () => {
  Object.defineProperty(globalThis, 'localStorage', { configurable: true, get() { throw new Error('unavailable'); } });
  try { assert.doesNotThrow(() => removeProjectEdits(1)); }
  finally { delete globalThis.localStorage; }
});
