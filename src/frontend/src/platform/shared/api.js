import { newRequestId } from './request-id.js';

export function readSaved(key, fallback) {
  try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch { return fallback; }
}
export function save(key, value) {
  try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* Server records remain authoritative. */ }
}
export function removeSaved(key) {
  try { localStorage.removeItem(key); } catch { /* Server records remain authoritative. */ }
}
export async function api(path, options = {}) {
  const response = await fetch(path, { cache: 'no-store', signal: AbortSignal.timeout(10000), ...options });
  const data = await response.json();
  if (!response.ok) {
    const error = new Error(typeof data.detail === 'string' ? data.detail : '입력 내용을 확인하고 다시 시도하세요.');
    error.status = response.status;
    throw error;
  }
  return data;
}
export function jsonRequest(method, body) {
  return { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) };
}

export function removeProjectEdits(projectId) {
  try {
    const prefix = `requirements-${projectId}-edit-`;
    for (let index = localStorage.length - 1; index >= 0; index--) {
      const key = localStorage.key(index);
      if (key?.startsWith(prefix)) localStorage.removeItem(key);
    }
  } catch { /* Browser storage may be unavailable. */ }
}
export function elapsedSeconds({ created_at, finished_at }) {
  return Math.max(0, (Date.parse(finished_at) - Date.parse(created_at)) / 1000).toFixed(1);
}
export async function reserveGeneration(projectId, document) {
  const key = `code-generation-${projectId}-${document.id}`;
  const payload = readSaved(key, null) ?? { request_id: newRequestId(), document_id: document.id, version: document.version };
  save(key, payload);
  const generation = await api(`/api/projects/${projectId}/generations`, jsonRequest('POST', payload));
  removeSaved(key);
  return generation;
}
