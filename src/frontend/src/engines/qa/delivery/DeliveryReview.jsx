import React, { useRef, useState } from 'react';
import { api, jsonRequest } from '../../../platform/shared/api.js';
import { newRequestId } from '../../../platform/shared/request-id.js';

const labels = { passed: '예상대로 동작함', failed: '문제 있음', unchecked: '미확인' };

export function deliveryBlocker(state, preview, rows) {
  if (!state) return '납품 조건을 확인하고 있습니다.';
  if (!state.verification_id) return state.blockers?.[0] ?? '이 생성본의 자동 검사 통과가 필요합니다.';
  if (preview?.status !== 'ready' || !preview.requests) return '현재 생성본의 미리보기를 열어 직접 확인하세요.';
  if (!rows.length || rows.some(row => row.result !== 'passed' || row.preview_id !== preview.id))
    return '현재 미리보기에서 모든 항목을 직접 확인하세요.';
  if (rows.some(row => !row.note.trim())) return '직접 확인한 내용을 항목마다 메모에 적으세요.';
  return '';
}

export default function DeliveryReview({ dialog, state, preview, generation, base, disabled, onSaved, onChecks, onInspection }) {
  const [notes, setNotes] = useState({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const request = useRef(null);
  const title = useRef(null);
  const current = state?.can_download ? state.current_approval : null;
  const saved = new Map((state?.observations ?? []).map(item => [item.scenario_id, item]));
  const approved = new Map((current?.observations ?? []).map(item => [item.scenario_id, item]));
  const rows = Object.entries(state?.scenarios ?? {}).map(([id, scenario]) => {
    const record = saved.get(id);
    const signed = approved.get(id);
    const matchesPreview = preview?.id && record?.preview_id === preview.id;
    return { id, scenario, preview_id: record?.preview_id, result: current
      ? (signed?.passed ? 'passed' : 'unchecked')
      : matchesPreview ? record.result : 'unchecked',
      note: current ? signed?.note ?? '' : notes[preview?.id]?.[id] ?? (matchesPreview ? record.note : '') };
  });
  const blocker = current ? '' : deliveryBlocker(state, preview, rows);

  async function approve() {
    if (blocker || disabled || busy || current) return;
    setBusy(true);
    setError('');
    const body = {
      preview_id: preview.id, verification_id: state.verification_id, confirmed: true,
      observations: rows.map(row => ({ scenario_id: row.id, passed: true, note: row.note.trim() })),
    };
    const signature = JSON.stringify(body);
    if (request.current?.signature !== signature) request.current = { signature, id: newRequestId() };
    try {
      await api(base + '/approval', jsonRequest('POST', { ...body, request_id: request.current.id }));
      if (!await onSaved()) setError('승인 기록을 다시 불러오지 못했습니다.');
      else title.current?.focus();
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  }

  return <dialog ref={dialog} className="delivery-review" aria-labelledby="delivery-review-title">
    <div className="delivery-review-heading">
      <h2 ref={title} id="delivery-review-title" tabIndex={-1}>납품 검토</h2>
      <button type="button" className="secondary" onClick={() => dialog.current.close()}>닫기</button>
    </div>
    <p className="muted">승인 문서 v{generation.document_version} · 생성본 {generation.id.slice(0, 8)}</p>
    <div className="delivery-review-heading">
      <strong>{state?.verification_id ? '자동 검사 통과' : '자동 검사 통과 필요'}</strong>
      <button type="button" className="secondary" onClick={onInspection}>검사 기록 보기</button>
    </div>
    <div>
      <h3>직접 확인</h3>
      <ul className="delivery-review-checks">
        {rows.map(row => <li key={row.id}>
          <strong>{row.scenario.steps.join(' · ')}</strong>
          <p>{row.scenario.expected}</p>
          <p>{labels[row.result]}</p>
          {row.result === 'failed' && row.note && <p>{row.note}</p>}
          {row.result === 'passed' && <label>확인 메모
            <input maxLength={2000} value={row.note} readOnly={!!current} disabled={busy}
              onChange={event => {
                const value = event.target.value;
                setNotes(previous => ({ ...previous, [preview.id]: { ...previous[preview.id], [row.id]: value } }));
              }} />
          </label>}
        </li>)}
      </ul>
      <p role="status">{current ? '납품 승인 완료' : blocker || '이 생성본을 납품할 수 있습니다.'}</p>
      {error && !current && <p role="alert" className="failure">{error}</p>}
      <div className="delivery-review-actions">
        {current ? <a className="delivery-download" href={base + '/bundle'} download>ZIP 다운로드</a> : <>
          <button type="button" className="secondary" onClick={onChecks}>확인 항목으로 돌아가기</button>
          <button type="button" disabled={!!blocker || disabled || busy} onClick={approve}>
            {busy ? '납품 승인 중…' : '이 생성본 납품 승인'}
          </button>
        </>}
      </div>
    </div>
  </dialog>;
}
