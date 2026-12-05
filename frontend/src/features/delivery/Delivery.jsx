import React, { useCallback, useEffect, useRef, useState } from 'react';
import { api, jsonRequest } from '../../shared/api.js';
import PreviewPanel from './PreviewPanel.jsx';
import { newRequestId } from '../../shared/request-id.js';

const feedbackStatuses = {
  queued: '재현·재검증 대기',
  running: '독립 검사 중',
  repair_queued: '재현됨 · 수정 대기',
  repairing: '수정 중',
  passed: '수정본 독립 검사 통과',
  held: '보류',
};

const feedbackErrors = {
  preview_unmapped: '승인된 검사에서 이 증상을 확인할 관측을 찾지 못했습니다.',
  preview_not_reproduced: '연결된 검사에서 제보한 증상이 재현되지 않았습니다.',
  preview_observation_incomplete: '화면 연결 또는 관측이 완료되지 않았습니다.',
  preview_execution_failed: '증상을 확인하기 전에 앱 실행이 실패했습니다.',
  preview_regression: '수정본의 전체 승인 검사가 통과하지 않았습니다. 검증 기록을 확인하세요.',
  repair_limit: '동일 문제의 자동 수정 3회를 사용했습니다.',
};

export default function Delivery({ projectId, generation, available, disabled, onRevise, onPreview, onOpenGeneration, workspace }) {
  const base = `/api/projects/${projectId}/generations/${generation.id}/delivery`;
  const [state, setState] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [notes, setNotes] = useState({});
  const [checked, setChecked] = useState({});
  const [confirmed, setConfirmed] = useState(false);
  const [feedbackKind, setFeedbackKind] = useState('defect');
  const [feedbackNote, setFeedbackNote] = useState('');
  const [feedbackError, setFeedbackError] = useState('');
  const feedbackRequest = useRef(null);
  const load = useCallback(async () => {
    try { setState(await api(base)); setError(''); } catch (failure) { setError(failure.message); }
  }, [base]);
  useEffect(() => { load(); const timer = setInterval(load, 2500); return () => clearInterval(timer); }, [load]);
  useEffect(() => { setChecked({}); setNotes({}); setConfirmed(false); }, [generation.id, state?.verification_id]);
  const preview = state?.previews.find(row => ['queued', 'starting', 'ready'].includes(row.status));
  const browserStorage = generation.implementation?.storage === 'localStorage';
  const feedback = state?.feedback ?? [];
  const feedbackPending = feedback.some(row => ['queued', 'running', 'repair_queued', 'repairing'].includes(row.verification_status));
  const ids = Object.keys(state?.scenarios ?? {});
  async function act(path, body) {
    setBusy(true); setError('');
    try { await api(base + path, jsonRequest('POST', body)); await load(); return true; }
    catch (failure) { setError(failure.message); }
    finally { setBusy(false); }
  }
  function url() {
    if (preview.hostname) return `http://${preview.hostname}:${preview.port}/`;
    const value = new URL(window.location.href);
    value.port = String(preview.port); value.pathname = '/'; value.search = ''; value.hash = '';
    return value.href;
  }
  async function submitFeedback(event) {
    event.preventDefault();
    const fields = { preview_id: preview.id, kind: feedbackKind, note: feedbackNote.trim() };
    if (feedbackRequest.current?.fields !== JSON.stringify(fields)) {
      feedbackRequest.current = { fields: JSON.stringify(fields), id: newRequestId() };
    }
    setBusy(true); setFeedbackError('');
    try {
      await api(base + '/feedback', jsonRequest('POST', { ...fields, request_id: feedbackRequest.current.id }));
      setFeedbackNote(''); setConfirmed(false);
      feedbackRequest.current = null;
      await load();
    } catch (failure) { setFeedbackError(failure.message); }
    finally { setBusy(false); }
  }
  const feedbackHistory = feedback.length > 0 && (<div aria-label="미리보기 요청 내역">
      <h5>미리보기 요청 내역</h5>
      {feedback.map(row => {
        const revise = row.kind === 'requirements_change' || row.error === 'preview_requirements_change';
        return <div key={row.id}>
          <p>{row.note}</p>
          <p role="status">{revise ? '요구사항 변경 · 새 버전 검토 및 승인 필요' : feedbackStatuses[row.verification_status]}</p>
          {revise && available && <button type="button" disabled={disabled || busy} onClick={() => onRevise(row.note)}>요구사항 편집·재승인으로 이동</button>}
          {row.error && !revise && <p className="failure">{feedbackErrors[row.error] ?? '요청이 보류됐습니다. 검증 기록에서 사유를 확인하세요.'}</p>}
          {row.fixed_generation_id && (row.fixed_generation_id === generation.id
            ? <p>위에서 미리보기를 시작해 수정된 동작을 직접 확인하세요.</p>
            : <button type="button" className="secondary" onClick={() => onOpenGeneration(row.fixed_generation_id)}>수정본 미리보기로 이동</button>)}
        </div>;
      })}
    </div>);
  const canEmbed = preview?.status === 'ready' && window.location.origin === import.meta.env.VITE_PREVIEW_FRAME_ANCESTOR
    && new URL(url()).origin !== window.location.origin;
  return <section className={workspace ? 'preview-workspace' : 'preview-actions'} id={`delivery-${generation.id}`} aria-label="직접 확인과 결과물">
    {onPreview && <div className="preview-launch">
      <button type="button" disabled={!state || !available || disabled || busy} onClick={async () => {
        if (preview || await act('/previews', { request_id: newRequestId() })) onPreview();
      }}>{busy ? '미리보기 요청 중…' : '미리보기 열기'}</button>
      {error && <p role="alert" className="failure">{error}</p>}
      {feedbackHistory}
    </div>}
    {workspace && <>
    {preview?.status !== 'ready' && <p role="status">{preview ? '미리보기 준비 중…' : state?.previews[0]?.error ?? '실행 중인 미리보기가 없습니다.'}</p>}
    {preview?.status === 'ready' && <>
      {canEmbed &&
        <iframe className="app-preview-frame" title="생성된 웹앱" src={url()}
          sandbox={browserStorage ? 'allow-scripts allow-forms allow-same-origin' : 'allow-scripts allow-forms'} />}
      <PreviewPanel state={state} preview={preview} base={base} disabled={disabled || !available} onSaved={load} />
    </>}
    {preview?.status === 'ready' && <p><a href={url()} target="_blank" rel="noopener noreferrer">새 화면에서 앱 열기</a></p>}
    <details className="delivery-details"><summary>미리보기 관리·최종 승인</summary>
    <p className="muted">{browserStorage
      ? '이 미리보기의 브라우저 저장값은 새로고침해도 유지됩니다. 새 미리보기는 별도 저장 공간을 사용합니다.'
      : '앱의 메모리 데이터는 미리보기 종료 시 사라집니다.'}</p>
    <button type="button" disabled={!available || disabled || busy || !!preview} onClick={() => act('/previews', { request_id: newRequestId() })}>미리보기 시작</button>
    {preview && <>
      <p role="status">{preview.status === 'ready' ? '미리보기 준비됨' : '미리보기 준비 중…'}</p>
      {preview.status === 'ready' && preview.hostname && !['localhost', '127.0.0.1'].includes(window.location.hostname)
        && <p>원격 호스트에서는 이 브라우저의 로컬 포트 {preview.port}을 미리보기 호스트의 같은 포트로 전달해야 합니다.</p>}
      <button type="button" disabled={busy} onClick={() => act(`/previews/${preview.id}/stop`, {})}>미리보기 종료</button>
      {preview.status === 'ready' && available && <form onSubmit={submitFeedback}>
        <h5>미리보기 개선 요청</h5>
        <label>요청 유형<select value={feedbackKind} disabled={busy} onChange={event => setFeedbackKind(event.target.value)}>
          <option value="defect">승인된 동작과 다른 문제</option>
          <option value="requirements_change">요구사항 변경</option>
        </select></label>
        <label>발견 내용 또는 원하는 변경<textarea value={feedbackNote} maxLength={2000} required disabled={busy}
          placeholder="어떤 조작을 했고 어떤 결과를 봤는지 적어 주세요."
          onChange={event => setFeedbackNote(event.target.value)} /></label>
        {!preview.requests && <p className="muted">앱을 열면 동작 기록이 반영된 뒤 제출할 수 있습니다.</p>}
        <button type="submit" disabled={disabled || busy || !preview.requests || !feedbackNote.trim() || (feedbackKind === 'defect' && feedbackPending)}>개선 요청 제출</button>
      </form>}
    </>}
    {feedbackError && <p role="alert" className="failure">{feedbackError}</p>}
    {feedbackHistory}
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
    </details>
    {error && <p role="alert" className="failure">{error}</p>}
    </>}
  </section>;
}
