import React, { useCallback, useEffect, useState } from 'react';
import { api, jsonRequest } from './api.js';
import { newRequestId } from './request-id.js';

export default function Delivery({ projectId, generation, available, disabled }) {
  const base = `/api/projects/${projectId}/generations/${generation.id}/delivery`;
  const [state, setState] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [notes, setNotes] = useState({});
  const [checked, setChecked] = useState({});
  const [confirmed, setConfirmed] = useState(false);
  const load = useCallback(async () => {
    try { setState(await api(base)); setError(''); } catch (failure) { setError(failure.message); }
  }, [base]);
  useEffect(() => { load(); const timer = setInterval(load, 2500); return () => clearInterval(timer); }, [load]);
  useEffect(() => { setChecked({}); setNotes({}); setConfirmed(false); }, [generation.id, state?.verification_id]);
  const preview = state?.previews.find(row => ['queued', 'starting', 'ready'].includes(row.status));
  const ids = Object.keys(state?.scenarios ?? {});
  async function act(path, body) {
    setBusy(true); setError('');
    try { await api(base + path, jsonRequest('POST', body)); await load(); }
    catch (failure) { setError(failure.message); }
    finally { setBusy(false); }
  }
  function url() {
    const value = new URL(window.location.href);
    value.port = String(preview.port); value.pathname = '/'; value.search = ''; value.hash = '';
    return value.href;
  }
  return <section aria-label="직접 확인과 결과물">
    <h4>앱 직접 확인·결과물 받기</h4>
    <p className="muted">생성된 HTML·CSS·JS 화면 또는 HTTP API를 새 탭에서 직접 확인합니다. UI 입력·클릭·표시 상태는 독립 브라우저 검사로 확인합니다. 브라우저 저장·외부 API·WebSocket은 후속 범위이며 메모리 데이터는 미리보기 종료 시 사라집니다.</p>
    <button type="button" disabled={!available || disabled || busy || !!preview} onClick={() => act('/previews', { request_id: newRequestId() })}>미리보기 시작</button>
    {preview && <>
      <p role="status">{preview.status === 'ready' ? '미리보기 준비됨' : '미리보기 준비 중…'}</p>
      {preview.status === 'ready' && <a href={url()} target="_blank" rel="noopener noreferrer">새 화면에서 앱 열기</a>}
      <button type="button" disabled={busy} onClick={() => act(`/previews/${preview.id}/stop`, {})}>미리보기 종료</button>
    </>}
    {state?.previews[0]?.error && <p className="failure">{state.previews[0].error}</p>}
    {state?.blockers.map(message => <p className="failure" key={message}>{message}</p>)}
    {ids.map(id => <div key={id}>
      <p><strong>{id}</strong> · {state.scenarios[id].kind}</p>
      <ol>{state.scenarios[id].steps.map((step, index) => <li key={index}>{step}</li>)}</ol>
      <p>기대 결과: {state.scenarios[id].expected}</p>
      <label><input type="checkbox" checked={!!checked[id]} onChange={event => { setChecked({ ...checked, [id]: event.target.checked }); setConfirmed(false); }} />직접 조작해 기대 결과와 일치함을 확인했습니다</label>
      <label>확인 결과<input value={notes[id] ?? ''} maxLength={2000} onChange={event => { setNotes({ ...notes, [id]: event.target.value }); setConfirmed(false); }} /></label>
    </div>)}
    <label><input type="checkbox" checked={confirmed} onChange={event => setConfirmed(event.target.checked)} />현재 코드와 모든 시나리오를 직접 확인하고 최종 승인합니다</label>
    <button type="button" disabled={!available || disabled || busy || !confirmed || !ids.length || state?.blockers.length > 0 || preview?.status !== 'ready' || !ids.every(id => checked[id] && notes[id]?.trim())}
      onClick={() => act('/approval', { request_id: newRequestId(), preview_id: preview.id, verification_id: state.verification_id, confirmed: true,
        observations: ids.map(id => ({ scenario_id: id, passed: checked[id], note: notes[id] })) })}>직접 확인 기록·최종 승인</button>
    {state?.approved && <p>이 코드·검사 버전의 직접 확인과 최종 승인을 기록했습니다.</p>}
    {state?.can_download && <a href={base + '/bundle'}>앱·실행 안내·검사 결과 ZIP 다운로드</a>}
    {error && <p role="alert" className="failure">{error}</p>}
  </section>;
}
