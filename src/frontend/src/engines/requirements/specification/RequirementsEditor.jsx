import React, { useEffect, useRef, useState } from 'react';
import { api, jsonRequest, readSaved, save, removeSaved } from '../../../platform/shared/api.js';
import { newRequestId } from '../../../platform/shared/request-id.js';

const kinds = { normal: '정상', exception: '예외', permission: '권한' };
const lines = value => value.split('\n');
const cleanLines = value => value.map(item => item.trim()).filter(Boolean);
let editorSession;
function storageKey(projectId, documentId) {
  if (!editorSession) {
    try {
      editorSession = sessionStorage.getItem('requirements-editor-session') || newRequestId();
      sessionStorage.setItem('requirements-editor-session', editorSession);
    } catch { editorSession = newRequestId(); }
  }
  return `requirements-${projectId}-edit-${documentId}-${editorSession}`;
}

export default function RequirementsEditor({ projectId, document, baseLatestVersion, latestVersion, feedbackNote, disabled, onSaved, onCancel, onBusy }) {
  const key = storageKey(projectId, document.id);
  const restored = useRef(readSaved(key, null));
  const [content, setContent] = useState(() => restored.current?.content ?? structuredClone(document.content));
  const [checksText, setChecksText] = useState(() => restored.current?.checksText ?? {});
  const [note, setNote] = useState(() => restored.current?.note ?? '');
  const expectedVersion = useRef(restored.current?.expectedVersion ?? baseLatestVersion);
  const request = useRef(restored.current?.request ?? null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const active = useRef(true);
  const heading = useRef(null);
  useEffect(() => () => { active.current = false; }, []);
  useEffect(() => { if (feedbackNote) heading.current?.focus(); }, [feedbackNote]);
  useEffect(() => { save(key, { content, checksText, note, expectedVersion: expectedVersion.current, request: request.current }); }, [key, content, checksText, note]);
  function update(field, value) { setContent(previous => ({ ...previous, [field]: value })); }
  function roleAt(index, field, value) {
    update('roles', content.roles.map((role, i) => i === index ? { ...role, [field]: value } : role));
  }
  function requirementAt(index, field, value) {
    update('requirements', content.requirements.map((item, i) => i === index ? { ...item, [field]: value } : item));
  }
  function scenarioAt(requirementIndex, index, field, value) {
    requirementAt(requirementIndex, 'scenarios', content.requirements[requirementIndex].scenarios.map((item, i) => i === index ? { ...item, [field]: value } : item));
  }
  async function submit(event) {
    event.preventDefault();
    if (saving || disabled) return;
    let normalized;
    try { normalized = {
      ...content,
      roles: content.roles.map(role => ({ ...role, permissions: cleanLines(role.permissions) })),
      in_scope: cleanLines(content.in_scope), out_of_scope: cleanLines(content.out_of_scope),
      open_questions: cleanLines(content.open_questions),
      requirements: content.requirements.map(item => ({ ...item,
        scenarios: item.scenarios.map((scenario, si) => {
          const ri = content.requirements.indexOf(item);
          const text = checksText[`${ri}:${si}`];
          const checks = text === undefined ? scenario.http_checks : text.trim() ? JSON.parse(text) : null;
          if (text?.trim() && !Array.isArray(checks)) throw new Error('검사 목록은 JSON 배열이어야 합니다.');
          const { http_checks: _httpChecks, ...rest } = scenario;
          return { ...rest, steps: cleanLines(scenario.steps), ...(checks ? { http_checks: checks } : {}) };
        }),
      })),
    }; } catch { setError('HTTP 세부 검사 JSON 형식을 확인하세요.'); return; }
    const body = { base_version: document.version, expected_latest_version: expectedVersion.current, change_note: note, content: normalized };
    const payload = request.current && JSON.stringify(request.current.body) === JSON.stringify(body)
      ? request.current : { id: newRequestId(), body };
    request.current = payload;
    save(key, { content, checksText, note, expectedVersion: expectedVersion.current, request: payload });
    setSaving(true); onBusy(true); setError('');
    try {
      const saved = await api(`/api/projects/${projectId}/requirements/${document.id}/revisions`, jsonRequest('POST', { request_id: payload.id, ...body }));
      removeSaved(key);
      if (active.current) onSaved(saved);
    } catch (failure) { if (active.current) setError(failure.message); }
    finally { if (active.current) setSaving(false); onBusy(false); }
  }
  return <form className="requirement-editor" onSubmit={submit} aria-label="요구사항 문서 편집">
    <h3 ref={heading} tabIndex={-1}>v{document.version}을 바탕으로 새 버전 작성</h3>
    {feedbackNote && <p>미리보기 변경 요청 · {feedbackNote}</p>}
    <p className="muted">저장하면 승인 전 새 버전이 됩니다. 입력은 이 브라우저에 임시 보관됩니다. 기존 요구사항 ID는 유지됩니다.</p>
    {latestVersion !== expectedVersion.current && <p className="failure" role="alert">새 버전이 저장됐습니다. 입력은 보관됩니다. 편집을 닫고 최신 버전과 비교하세요.</p>}
    <fieldset disabled={saving || disabled}>
      <label>앱 목적<textarea value={content.purpose} required maxLength={4000} onChange={event => update('purpose', event.target.value)} /></label>
      <h4>역할·권한</h4>
      {content.roles.map((role, index) => <div className="editor-item" key={index}>
        <label>역할 {index + 1} 이름<input value={role.name} required maxLength={4000} onChange={event => roleAt(index, 'name', event.target.value)} /></label>
        <label>역할 {index + 1} 권한, 한 줄에 하나<textarea value={role.permissions.join('\n')} onChange={event => roleAt(index, 'permissions', lines(event.target.value))} /></label>
        <button type="button" className="secondary" onClick={() => update('roles', content.roles.filter((_, i) => i !== index))}>역할 {index + 1} 제거</button>
      </div>)}
      <button type="button" className="secondary" onClick={() => update('roles', [...content.roles, { name: '', permissions: [] }])}>역할 추가</button>
      <label>포함 범위, 한 줄에 하나<textarea value={content.in_scope.join('\n')} onChange={event => update('in_scope', lines(event.target.value))} /></label>
      <label>제외 범위, 한 줄에 하나<textarea value={content.out_of_scope.join('\n')} onChange={event => update('out_of_scope', lines(event.target.value))} /></label>
      <h4>요구사항과 확인 시나리오</h4>
      {content.requirements.map((item, index) => <div className="editor-item" key={index}>
        <p className="muted">{item.id ?? '저장 시 새 ID 부여'}</p>
        <label>요구사항 {index + 1} 이름<input value={item.title} required maxLength={4000} onChange={event => requirementAt(index, 'title', event.target.value)} /></label>
        <label>요구사항 {index + 1} 업무 규칙<textarea value={item.description} required maxLength={4000} onChange={event => requirementAt(index, 'description', event.target.value)} /></label>
        {item.scenarios.map((scenario, scenarioIndex) => <div className="editor-scenario" key={scenarioIndex}>
          <label>요구사항 {index + 1} 시나리오 {scenarioIndex + 1} 종류<select value={scenario.kind} onChange={event => scenarioAt(index, scenarioIndex, 'kind', event.target.value)}>
            {Object.entries(kinds).map(([kind, label]) => <option key={kind} value={kind}>{label}</option>)}
          </select></label>
          <label>요구사항 {index + 1} 시나리오 {scenarioIndex + 1} 절차, 한 줄에 하나<textarea value={scenario.steps.join('\n')} required onChange={event => scenarioAt(index, scenarioIndex, 'steps', lines(event.target.value))} /></label>
          <label>요구사항 {index + 1} 시나리오 {scenarioIndex + 1} 기대 결과<textarea value={scenario.expected} required maxLength={4000} onChange={event => scenarioAt(index, scenarioIndex, 'expected', event.target.value)} /></label>
          <label>HTTP 세부 검사 목록 (선택, JSON)<textarea value={checksText[`${index}:${scenarioIndex}`] ?? (scenario.http_checks ? JSON.stringify(scenario.http_checks, null, 2) : '')}
            onChange={event => setChecksText(previous => ({ ...previous, [`${index}:${scenarioIndex}`]: event.target.value }))} /></label>
          <p className="muted">요청·기대 응답·원문 근거를 검토하는 HTTP 앱용 검사 목록입니다. 추가하면 모든 시나리오에 작성하고 새 버전을 승인해야 합니다. 형식: id, source, request(method, path, headers, body, expected). 길이 표본은 본문 필드에 {JSON.stringify({ $sample_text: 101 })}로 지정합니다.</p>
          <button type="button" className="secondary" disabled={Object.keys(checksText).length > 0} onClick={() => requirementAt(index, 'scenarios', item.scenarios.filter((_, i) => i !== scenarioIndex))}>시나리오 {scenarioIndex + 1} 제거</button>
        </div>)}
        <div className="actions">{Object.entries(kinds).map(([kind, label]) => <button key={kind} type="button" className="secondary" onClick={() => requirementAt(index, 'scenarios', [...item.scenarios, { kind, steps: [], expected: '' }])}>{label} 시나리오 추가</button>)}</div>
        <div className="actions"><button type="button" className="secondary danger" disabled={Object.keys(checksText).length > 0} onClick={() => update('requirements', content.requirements.filter((_, i) => i !== index))}>요구사항 {index + 1} 제거</button></div>
      </div>)}
      <button type="button" className="secondary" onClick={() => update('requirements', [...content.requirements, { id: null, title: '', description: '', scenarios: [] }])}>요구사항 추가</button>
      <label>미정 사항·추가 질문, 한 줄에 하나<textarea value={content.open_questions.join('\n')} onChange={event => update('open_questions', lines(event.target.value))} /></label>
      <label>변경 이유<textarea value={note} required maxLength={4000} onChange={event => setNote(event.target.value)} placeholder="확정한 답변과 변경한 내용을 기록하세요." /></label>
      {error && <p className="failure" role="alert">{error}</p>}
      <div className="actions"><button>{saving ? '저장 중…' : '승인 전 새 버전으로 저장'}</button>
        <button type="button" className="secondary" onClick={onCancel}>편집 닫기</button></div>
    </fieldset>
  </form>;
}
