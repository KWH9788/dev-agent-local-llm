import React, { useEffect, useState } from 'react';
import { api, jsonRequest } from '../../../platform/shared/api.js';
import VerificationRuns from '../verification/VerificationRuns.jsx';
import { labels, link } from './QaConsole.jsx';
import { finished, generationRuns, segment } from './run.js';

const root = '/api/qa-next/runs';

function Archive({projectId, generations, generation}) {
  const [open, setOpen] = useState(false);
  const [selected, setSelected] = useState(generation.id);
  const rows = generations.filter(row => row.status === 'completed');
  const record = rows.find(row => row.id === selected);
  return <details onToggle={event => setOpen(event.currentTarget.open)}>
    <summary>이전 QA 기록 보기 · 읽기 전용</summary>
    {open && <>
      <label>생성본 선택
        <select value={selected} onChange={event => setSelected(event.target.value)}>
          {rows.map(row => <option key={row.id} value={row.id}>v{row.document_version} · {row.id}</option>)}
        </select>
      </label>
      {record && <VerificationRuns key={record.id} projectId={projectId} generation={record} readOnly />}
    </>}
  </details>;
}

export function RunSummary({run, generation}) {
  if (!run) return <h2>자동 검사 전</h2>;
  const passed = run.status === 'passed';
  const matched = passed && run.result_generation_id === generation.id;
  return <>
    <h2>{matched ? '자동 검사 통과 · 미리보기에서 직접 확인하세요'
      : passed ? '이 생성본에 적용할 수 없는 통과 기록'
      : labels[run.status] ?? '검사 상태 확인 필요'}</h2>
    {passed && !matched && run.result_generation_id &&
      <p>수정된 생성본 {run.result_generation_id}의 미리보기를 확인하세요.</p>}
    <a href={link(finished(run.status), run.id)} target="_blank" rel="noreferrer">
      {finished(run.status) ? '결과 보고서 열기' : '실시간 관제 열기'}
    </a>
  </>;
}

export default function QaGate(props) {
  const {generation, projectId, available, disabled, showRecord} = props;
  const [state, setState] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  useEffect(() => {
    let closed = false;
    let timer;
    async function update() {
      try {
        const {active} = await api(root + '/config');
        if (typeof active !== 'boolean') throw new Error();
        const rows = active ? await api(root + '?generation_id=' + segment(generation.id)) : [];
        if (!closed) setState({active, rows});
      } catch {
        if (!closed) setState({offline: true});
      } finally {
        if (!closed) timer = setTimeout(update, 3000);
      }
    }
    if (!busy) update();
    return () => { closed = true; clearTimeout(timer); };
  }, [generation.id, busy]);

  if (!state) return <p role="status">검사 설정 확인 중</p>;
  if (state.offline) return <p role="alert">검사 설정과 실행 기록을 다시 확인하고 있습니다.</p>;
  if (!state.active) return <VerificationRuns {...props} />;
  const rows = generationRuns(state.rows, projectId, generation);
  const run = rows[0];
  const canStart = available && !disabled && !busy && !showRecord &&
    (!run || (run.status === 'passed' && !run.result_generation_id) || ['failed', 'held', 'stopped'].includes(run.status));
  async function start() {
    if (!canStart) return;
    setBusy(true);
    setError('');
    try {
      await api(root, jsonRequest('POST', {generation_id: generation.id}));
    } catch (failure) {
      setError(failure.message);
    } finally {
      setState(null);
      setBusy(false);
    }
  }
  return <section className="verification-summary" aria-label="독립 검증">
    <p>승인 문서 v{generation.document_version} · 검사 대상 생성본 {generation.id.slice(0, 8)}</p>
    <RunSummary run={run} generation={generation} />
    {error && <p role="alert" className="failure">{error}</p>}
    {canStart && <button type="button" className="secondary" onClick={start}>자동 검사 요청</button>}
    {rows.length > 1 && <details open={showRecord || undefined}>
      <summary>이 생성본의 지난 실행 {rows.length - 1}건</summary>
      {rows.slice(1).map(row => <p key={row.id}>
        <a href={link(finished(row.status), row.id)} target="_blank" rel="noreferrer">
          {new Date(row.created_at).toLocaleString('ko-KR')} · {labels[row.status]}
        </a>
      </p>)}
    </details>}
    <Archive {...props} />
  </section>;
}