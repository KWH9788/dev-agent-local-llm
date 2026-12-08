import React, { useCallback, useEffect, useRef, useState } from 'react';
import { api, jsonRequest } from '../../shared/api.js';
import { newRequestId } from '../../shared/request-id.js';

const labels = { queued: '독립 검사 대기', running: '독립 검사 중', repair_queued: '자동 수정 대기', repairing: '코드 수정 중', passed: '자동 검사 통과 · 직접 확인 필요', held: '보류 · 확인 필요' };

export default function VerificationRuns({ projectId, generation, available, disabled, showRecord = false }) {
  const base = `/api/projects/${projectId}/generations/${generation.id}/verifications`;
  const [loaded, setLoaded] = useState(false);
  const [record, setRecord] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const request = useRef(null);
  const revision = useRef(0);
  const evidenceHeading = useRef(null);
  useEffect(() => { if (showRecord) evidenceHeading.current?.focus(); }, [showRecord]);
  const load = useCallback(async () => {
    const current = ++revision.current;
    try {
      const data = await api(base);
      const detail = data.verifications[0] ? await api(`${base}/${data.verifications[0].id}`) : null;
      if (current === revision.current) { setRecord(detail); setLoaded(true); setError(''); }
    } catch (failure) { if (current === revision.current) setError(failure.message); }
  }, [base]);
  useEffect(() => {
    load(); const timer = setInterval(load, 3000);
    return () => { ++revision.current; clearInterval(timer); };
  }, [load]);
  async function reserve() {
    setBusy(true);
    request.current ??= { request_id: newRequestId() };
    try { await api(base, jsonRequest('POST', request.current)); request.current = null; await load(); }
    catch (failure) { setError(failure.message); }
    finally { setBusy(false); }
  }
  async function cancel() {
    setBusy(true);
    try { await api(`${base}/${record.id}/cancel`, jsonRequest('POST', {})); await load(); }
    catch (failure) { setError(failure.message); }
    finally { setBusy(false); }
  }
  return <section className="verification-summary" aria-label="독립 검증">
    <h2 ref={evidenceHeading} tabIndex={showRecord ? -1 : undefined}>{record?.status === 'held'
      ? '자동 검사 보류' : record ? labels[record.status] : '자동 검사 전'}</h2>
    {showRecord && <p>검사 대상 생성본 {generation.id.slice(0, 8)}</p>}
    {!record && !error && <p role="status">{loaded ? '아직 실행한 자동 검사가 없습니다.' : '검사 기록을 확인하고 있습니다.'}</p>}
    {error && <p role="alert" className="failure">{error}</p>}
    {record && <>
      {!record.current && <p className="failure">현재 승인본·코드·검사 기준을 충족하는 기록이 아닙니다. 현재 버전의 통과 근거로 사용할 수 없습니다.</p>}
      {record.help && <p className="failure">{record.help}</p>}
      {record.error && <p className="failure">{record.error}</p>}
      {['queued', 'repair_queued'].includes(record.status) && <>
        <p>검증을 기다리고 있습니다. 개발 세션이 실행 중이면 자동으로 진행됩니다.</p><button type="button" disabled={busy} onClick={cancel}>예약 취소</button>
      </>}
      <details open={showRecord || undefined}><summary>검사 기록 보기</summary>
      <p>현재 검사 생성본 {record.current_generation_id} · 검사 버전 {record.plan_sha256 ?? '준비 중'}</p>
      {record.plan && <p>검사 방식 · {[5, 6].includes(record.plan.schema_version) ? '독립 Chromium 브라우저' : '독립 HTTP 응답'}</p>}
      {record.attempts.map(attempt => <details key={attempt.id}>
        <summary>검사 {new Date(attempt.created_at).toLocaleString()} · {attempt.status}</summary>
        <p>생성본 {attempt.generation_id} · 종료 코드 {attempt.exit_code ?? '실행 전'}</p>
        {attempt.planning_trace?.length > 0 && <details><summary>계획 제안·내용 검토 기록</summary>
          <pre className="execution-log">{JSON.stringify(attempt.planning_trace, null, 2)}</pre>
        </details>}
        {attempt.results?.map(result => <details key={result.id}>
          <summary>{result.id} · {result.passed ? '통과' : '실패'}</summary>
          <p>승인된 기대 결과와 재현 조작·요청</p>
          <pre className="execution-log">{JSON.stringify(record.plan?.cases.find(item => item.id === result.id), null, 2)}</pre>
          {result.check_ids && <p>세부 검사 ID (응답 순서): {result.check_ids.join(', ')}</p>}
          <p>실제 관측</p><pre className="execution-log">{JSON.stringify(result.responses, null, 2)}</pre>
          {result.console_errors?.length > 0 && <><p>브라우저 오류</p><pre className="execution-log">{JSON.stringify(result.console_errors, null, 2)}</pre></>}
          {result.screenshot && <details><summary>관측 화면 · {result.screenshot.sha256}</summary>
            <img alt={`${result.id} 실제 검사 화면`} src={`data:image/png;base64,${result.screenshot.png_base64}`} style={{ maxWidth: '100%' }} />
          </details>}
          {result.defect && <><p>결함 보고서</p><pre className="execution-log">{JSON.stringify(result.defect, null, 2)}</pre></>}
        </details>)}
        <pre className="execution-log">{attempt.log || '실행 로그 대기 중'}</pre>
      </details>)}
      {record.repairs.map(repair => <p key={repair.id}>수정 {JSON.stringify(repair.issue_counts)} · {repair.status} · 생성본 {repair.generation_id}{repair.error && ` · ${repair.error}`}</p>)}
      </details>
    </>}
    {loaded && !record &&
      <button type="button" className="secondary" disabled={!available || disabled || busy || !!error} onClick={reserve}>
        자동 검사 요청
      </button>}
  </section>;
}
