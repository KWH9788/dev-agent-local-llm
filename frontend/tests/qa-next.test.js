import test from 'node:test';
import assert from 'node:assert/strict';
import { available, finished, segment, selectRun, launchBody, streamRun, archiveTitle, attempts, display } from '../src/features/qa-next/run.js';

test('history labels the approved version and distinguishes repeated steps across builds', () => {
  assert.equal(archiveTitle({project: 8, version: 4}), '프로젝트 8 · 승인 문서 v4');
  const rows = attempts([
    {id: 'a', build: 'e'.repeat(64), repeat: false},
    {id: 'a', build: 'e'.repeat(64), repeat: true},
    {id: 'a', build: 'f'.repeat(64), repeat: false},
  ]);
  assert.deepEqual(rows.map(row => row.sequence), [1, 2, 3]);
  assert.deepEqual(rows.map(row => row.kind), ['기본 검사', '재현 검사', '기본 검사']);
  assert.notEqual(rows[1].build, rows[2].build);
});

test('sensitive and non-scalar evidence is withheld', () => {
  for (const item of ['Authorization: Bearer leak', 'password=leak', '<script>leak</script>', {x: 'leak'}]) {
    assert.equal(display(item), '[비공개]');
  }
  assert.equal(display(0), '0');
  assert.equal(attempts([{build: 'token=leak'}])[0].build, null);
});

test('only an explicitly selected completed generation is submitted', () => {
  const rows = [{id: 'ready', status: 'completed'}, {id: 'draft', status: 'pending'}];
  assert.deepEqual(launchBody(rows, 'ready'), {generation_id: 'ready'});
  assert.equal(launchBody(rows, 'draft'), null);
  assert.equal(launchBody(rows, 'other'), null);
});

test('live updates require full snapshots of the selected run', () => {
  const snapshot = {id: 'first', status: 'running', steps: []};
  assert.deepEqual(streamRun(JSON.stringify(snapshot), 'first'), snapshot);
  assert.throws(() => streamRun(JSON.stringify(snapshot), 'other'));
  assert.throws(() => streamRun('{"id":"first"}', 'first'));
});

test('only supported server states allow control', () => {
  assert.deepEqual(available('running'), ['pause', 'stop']);
  assert.deepEqual(available('paused'), ['resume', 'stop']);
  assert.deepEqual(available('queued'), ['stop']);
  for (const status of ['held', 'passed', 'failed', 'stopped', 'unknown', 'constructor']) {
    assert.deepEqual(available(status), []);
  }
  assert.equal(finished('held'), true);
  assert.equal(finished('unknown'), false);
});

test('reports default to finished runs and missing IDs never fall back to other runs', () => {
  const rows = [{id: 'b', status: 'paused'}, {id: 'a', status: 'failed'}];
  assert.equal(selectRun(rows, null, true).id, 'a');
  assert.equal(selectRun(rows, null, false).id, 'b');
  assert.equal(selectRun(rows, 'missing', false), undefined);
});

test('evidence and run names stay within a single segment', () => {
  for (const value of ['..', '../other', 'a\\b', '', '.']) assert.throws(() => segment(value));
  assert.equal(segment('screen 2.png'), 'screen%202.png');
});
