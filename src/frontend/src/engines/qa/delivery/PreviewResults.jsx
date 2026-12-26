import React, { useRef, useState } from 'react';
import { newRequestId } from '../../../platform/shared/request-id.js';

const feedbackStatus = {
  queued: '검증 대기', running: '검증 중', repair_queued: '수정 대기',
  paused: '일시정지', failed: '검증 실패', stopped: '중단됨',
  repairing: '수정 중', held: '보류', cancelled: '취소됨', passed: '재검사 통과',
};

export default function PreviewResults({ scenarios, saved, labels, feedback, preview, disabled, onFeedback, onFixed, generationId }) {
  const [kind, setKind] = useState('defect');
  const [note, setNote] = useState('');
  const request = useRef(null);
  const ready = preview?.status === 'ready' && !!preview.requests;

  async function submit(event) {
    event.preventDefault();
    if (!ready || disabled || !note.trim()) return;
    const payload = { preview_id: preview.id, kind, note: note.trim() };
    const signature = JSON.stringify(payload);
    if (request.current?.signature !== signature) request.current = { signature, id: newRequestId() };
    if (await onFeedback({ ...payload, request_id: request.current.id })) {
      request.current = null;
      setNote('');
    }
  }
  return <>
    <ul className="preview-result-list">{scenarios.map(([id, scenario]) => {
      const row = saved.get(id);
      return <li key={id}>
        <strong>{scenario.steps.join(' · ')}</strong>
        <p>{labels[row?.result ?? 'unchecked']}</p>
        {row?.note && <p>{row.note}</p>}
      </li>;
    })}</ul>
    {ready ? <form className="preview-feedback-form" onSubmit={submit}>
      <label>요청 유형 <select value={kind} disabled={disabled} onChange={event => setKind(event.target.value)}>
        <option value="defect">동작 문제</option>
        <option value="requirements_change">요구사항 변경</option>
      </select></label>
      <label>발견한 내용<textarea value={note} maxLength={2000} required disabled={disabled}
        onChange={event => setNote(event.target.value)} /></label>
      <button disabled={disabled || !note.trim()}>개선 요청 보내기</button>
    </form> : <p className="muted">실행 중인 미리보기에서 앱을 연 뒤 개선 요청을 보낼 수 있습니다.</p>}
    <h2>요청 이력</h2>
    {!feedback.length && <p className="muted">아직 요청이 없습니다.</p>}
    {feedback.map(row => <article className="scenario-observation" key={row.id}>
      <strong>생성본 {row.generation_id.slice(0, 8)} · {row.kind === 'requirements_change'
        ? '요구사항 변경 기록됨' : feedbackStatus[row.verification_status] ?? '검증 상태 확인 중'}</strong>
      <p className="preview-feedback-note">{row.note}</p>
      {row.run_id && <a href={`/qa-next?run=${encodeURIComponent(row.run_id)}`} target="_blank" rel="noreferrer">제보 검사 보기</a>}
      {row.error && <p className="failure">{row.error}</p>}
      {row.fixed_generation_id && row.fixed_generation_id !== generationId
        && <button type="button" className="secondary" disabled={disabled}
          onClick={() => onFixed(row.fixed_generation_id)}>수정본 {row.fixed_generation_id.slice(0, 8)} 열기</button>}
    </article>)}
  </>;
}
