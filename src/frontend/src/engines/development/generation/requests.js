import { api, jsonRequest, readSaved, save, removeSaved } from '../../../platform/shared/api.js';
import { newRequestId } from '../../../platform/shared/request-id.js';

export async function reserveGeneration(projectId, document) {
  const key = `code-generation-${projectId}-${document.id}`;
  const payload = readSaved(key, null) ?? { request_id: newRequestId(), document_id: document.id, version: document.version };
  save(key, payload);
  const generation = await api(`/api/projects/${projectId}/generations`, jsonRequest('POST', payload));
  removeSaved(key);
  return generation;
}
