export const actions = {
  queued: ['stop'],
  running: ['pause', 'stop'],
  paused: ['resume', 'stop'],
};

export function available(status) {
  return Object.hasOwn(actions, status) ? actions[status] : [];
}

export function finished(status) {
  return ['held', 'passed', 'failed', 'stopped'].includes(status);
}

export function segment(value) {
  if (!value || /[/\\]/.test(value) || /^\.{1,2}$/.test(value)) throw new Error('Invalid path');
  return encodeURIComponent(value);
}

export function selectRun(rows, requested, reports) {
  if (requested) return rows.find(row => String(row.id) === requested);
  return rows.find(row => finished(row.status) === reports);
}

export function launchBody(rows, id) {
  return id && rows.some(row => row.id === id && row.status === 'completed')
    ? { generation_id: id } : null;
}

export function streamRun(raw, id) {
  const run = JSON.parse(raw);
  if (run?.id !== id || !Array.isArray(run.steps) || typeof run.status !== 'string') {
    throw new Error('Invalid run event');
  }
  return run;
}

const privateText = /authorization|\bbearer\s+|\bcookie\b|password|passwd|비밀번호|암호|api[-_ ]?key|secret|token|https?:\/\/[^/\s]+@|-----BEGIN .*PRIVATE KEY|<\/?[a-z][^>]*>/i;

export function display(value) {
  if (value == null || value === '') return '기록 없음';
  if (!['number', 'string', 'boolean'].includes(typeof value) || privateText.test(String(value))) {
    return '[비공개]';
  }
  return String(value);
}

export function archiveTitle(row) {
  return '프로젝트 ' + display(row.project) + ' · 승인 문서 v' + display(row.version);
}

export function attempts(steps) {
  return steps.map((step, index) => ({
    step,
    sequence: index + 1,
    build: /^[0-9a-f]{64}$/i.test(step.build) ? step.build : null,
    kind: step.repeat === true ? '재현 검사' : step.repeat === false ? '기본 검사' : '검사',
  }));
}

export function generationRuns(rows, projectId, generation) {
  return rows.filter(row => String(row.project) === String(projectId)
    && row.document_id === generation.document_id && row.version === generation.document_version
    && (row.generation_id === generation.id || row.result_generation_id === generation.id));
}