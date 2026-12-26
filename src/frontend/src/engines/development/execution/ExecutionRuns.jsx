import React, { useCallback, useEffect, useRef, useState } from 'react';
import { api, jsonRequest } from '../../../platform/shared/api.js';
import { newRequestId } from '../../../platform/shared/request-id.js';

const stages = { queued: '실행 대기', preparing: '실행 준비', build: '빌드 검사', startup: '앱 기동 검사', tests: '생성 테스트 실행' };
const errors = { cancelled: '예약을 취소했습니다.', worker_timeout: '실행기 응답 시간이 초과됐습니다.', stale_generation: '현재 승인본과 다른 생성 파일입니다.' };

export default function ExecutionRuns({ projectId, generation, available, disabled }) {
  const base = `/api/projects/${projectId}/generations/${generation.id}/runs`;
  const [rows, setRows] = useState([]);
  const [detail, setDetail] = useState(null);
  const [error, setError] = useState('');
  const [loadError, setLoadError] = useState('');
  const [busy, setBusy] = useState(false);
  const request = useRef(null);
  const revision = useRef(0);
  const load = useCallback(async () => {
    const current = ++revision.current;
    try {
      const data = await api(base);
      const latest = data.runs[0] ? await api(`${base}/${data.runs[0].id}`) : null;
      if (current !== revision.current) return;
      setRows(data.runs); setDetail(latest); setLoadError('');
    } catch (failure) { if (current === revision.current) setLoadError(failure.message); }
  }, [base]);
  useEffect(() => {
    load();
    const timer = setInterval(load, 2000);
    return () => { ++revision.current; clearInterval(timer); };
  }, [load]);
  const pending = rows.some(row => row.status === 'queued' || row.status === 'running');
  async function reserve() {
    setBusy(true); setError('');
    request.current ??= { request_id: newRequestId() };
    try {
      await api(base, jsonRequest('POST', request.current));
      request.current = null;
      await load();
    } catch (failure) { setError(failure.message); }
    finally { setBusy(false); }
  }
  async function cancel() {
    setBusy(true); setError('');
    try { await api(`${base}/${detail.id}/cancel`, jsonRequest('POST', {})); await load(); }
    catch (failure) { setError(failure.message); }
    finally { setBusy(false); }
  }
  async function download(id) {
    try {
      const data = await api(`${base}/${id}`);
      const url = URL.createObjectURL(new Blob([data.log], { type: 'text/plain;charset=utf-8' }));
      const link = document.createElement('a');
      link.href = url; link.download = `execution-${id}.log`; link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (failure) { setError(failure.message); }
  }
  return <section aria-label="생성 파일 실행">
    <button type="button" disabled={!available || disabled || pending || busy || !!loadError} onClick={reserve}>격리 실행 예약</button>
    {(error || loadError) && <p className="failure" role="alert">{error || loadError}</p>}
    {detail && <>
      <p>생성본 {generation.id} · 문서 v{generation.document_version}</p>
      <p role="status">{detail.status === 'completed' ? '생성 테스트 통과' : detail.status === 'failed' ? '실행 실패' : stages[detail.stage]}
        {detail.exit_code !== null && ` · 종료 코드 ${detail.exit_code}`}</p>
      {detail.error && <p className="failure">{errors[detail.error] ?? detail.error}</p>}
      {detail.status === 'queued' && <><p>실행을 기다리고 있습니다. 개발 세션이 실행 중이면 자동으로 진행됩니다.</p>
        <button type="button" disabled={busy} onClick={cancel}>예약 취소</button></>}
      <details><summary>최신 빌드·실행 로그</summary><pre className="execution-log">{detail.log || '실행 로그 대기 중'}</pre></details>
    </>}
    {!!rows.length && <details><summary>실행 이력</summary>{rows.map(row => <p key={row.id}>
      {new Date(row.created_at).toLocaleString()} · {row.status} · {row.exit_code ?? '실행 전'}
      <button type="button" className="secondary" onClick={() => download(row.id)}>로그 다운로드</button>
    </p>)}</details>}
    <p className="muted">빌드·기동·생성 테스트 실패는 실제 로그를 바탕으로 자동 수정·재검사를 예약합니다. 같은 실행 문제의 수정은 최대 3회이며 시간 초과·실행기 장애는 보류합니다. 결과의 요구사항별 검토와 직접 앱 확인이 필요합니다.</p>
  </section>;
}
