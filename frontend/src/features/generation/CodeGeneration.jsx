import React, { useCallback, useEffect, useState } from 'react';
import { api, jsonRequest, readSaved, removeSaved, save } from '../../shared/api.js';
import { newRequestId } from '../../shared/request-id.js';
import Delivery from '../delivery/Delivery.jsx';
import ExecutionRuns from '../execution/ExecutionRuns.jsx';
import VerificationRuns from '../verification/VerificationRuns.jsx';

const failureMessages = {
  configuration: '코드 모델 연결 설정이 필요합니다.',
  model_preparation_failed: '코드 모델 자동 준비에 실패했습니다. 복구 상태와 운영 로그를 확인하세요.',
  model_preparation_timeout: '코드 모델 준비 대기 시간이 초과됐습니다.',
  model_preparation_interrupted: '모델 준비 서비스가 재시작돼 코드 생성이 중단됐습니다.',
  model_manager_unavailable: '모델 자동 준비 서비스에 연결할 수 없습니다.',
  model_manager_configuration: '모델 자동 준비 서비스의 연결 설정을 확인해야 합니다.',
  unavailable_or_invalid_response: '코드 모델에 연결할 수 없거나 응답 형식이 올바르지 않습니다.',
  unavailable: '코드 모델을 호출하지 못했습니다.',
  timeout: '코드 모델 응답 대기 시간이 초과됐습니다.',
  response_truncated: '코드 모델 응답이 길이 한도에서 중단됐습니다.',
  invalid_model_response: '코드 모델 서버의 응답 형식을 확인해야 합니다.',
  invalid_json_response: '코드 모델이 올바른 JSON 객체를 반환하지 않았습니다.',
  invalid_generated_files: '코드 모델이 파일 형식이나 실행 환경 규격을 지키지 않았습니다.',
  invalid_browser_storage_declaration: '코드 모델이 브라우저 저장 방식을 올바르게 선언하지 않았습니다.',
  official_documents_unavailable: '설정한 공식 API 문서 스냅샷을 읽을 수 없습니다.',
  unsupported_requirements: '현재 지원하는 환경으로 요구사항을 구현할 수 없다는 응답을 받았습니다.',
  stale_approval: '생성 시작 전 승인 문서가 변경됐습니다. 최신 승인본을 확인하세요.',
  document_unavailable_or_busy: '문서를 사용할 수 없거나 다른 작업이 진행 중입니다.',
  interrupted: '서버 재시작으로 코드 생성이 중단됐습니다.',
  internal_error: '코드 생성 중 오류가 발생했습니다.',
};

export async function reserveGeneration(projectId, document) {
  const key = `code-generation-${projectId}-${document.id}`;
  const payload = readSaved(key, null) ?? { request_id: newRequestId(), document_id: document.id, version: document.version };
  save(key, payload);
  const generation = await api(`/api/projects/${projectId}/generations`, jsonRequest('POST', payload));
  removeSaved(key);
  return generation;
}

export default function CodeGeneration({ projectId, document, available, disabled, onRevise, stage, previewGeneration, onPreview }) {
  const [rows, setRows] = useState([]);
  const [error, setError] = useState('');
  const [sending, setSending] = useState(false);
  const load = useCallback(async () => {
    try {
      const result = await api(`/api/projects/${projectId}/generations`);
      setRows(result.generations.filter(row => row.document_id === document.id));
    } catch (failure) { setError(failure.message); }
  }, [projectId, document.id]);
  useEffect(() => { load(); const timer = setInterval(load, 3000); return () => clearInterval(timer); }, [load]);
  const pending = rows.some(row => row.status === 'pending');
  async function start() {
    setSending(true); setError('');
    try {
      await reserveGeneration(projectId, document);
      await load();
    } catch (failure) { setError(failure.message); }
    finally { setSending(false); }
  }
  async function download(id) {
    try {
      const result = await api(`/api/projects/${projectId}/generations/${id}`);
      const url = URL.createObjectURL(new Blob([JSON.stringify(result, null, 2)], { type: 'application/json' }));
      const link = window.document.createElement('a'); link.href = url; link.download = `generation-${id}.json`; link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (failure) { setError(failure.message); }
  }
  if (stage === 4) {
    const generation = rows.find(row => row.id === previewGeneration);
    return generation ? <Delivery key={generation.id} projectId={projectId} generation={generation}
      available={available} disabled={disabled} onRevise={onRevise} onOpenGeneration={onPreview} workspace />
      : <p role="status">미리보기의 생성본을 확인하고 있습니다.</p>;
  }
  const latest = rows[0];
  if (latest?.status === 'failed') {
    const previous = rows.find(row => row.status === 'completed');
    return <section aria-label="최신 생성 결과">
      <h2>최신 생성 실패</h2>
      <p>승인 문서 v{document.version} · 생성본 {latest.id.slice(0, 8)}</p>
      <p className="failure">{failureMessages[latest.error] ?? '코드 생성을 완료하지 못했습니다.'}</p>
      {error && <p role="alert">{error}</p>}
      {previous && available ? <>
        <VerificationRuns key={previous.id} projectId={projectId} generation={previous} available={available}
          disabled={disabled || pending || sending} summaryOnly />
        <Delivery key={previous.id} projectId={projectId} generation={previous} available={available}
          disabled={disabled || pending || sending} onRevise={onRevise} onOpenGeneration={onPreview}
          launchLabel={`이전 버전 미리보기 열기 · 생성본 ${previous.id.slice(0, 8)}`}
          onPreview={() => onPreview(previous.id)} />
      </> : <p>이 승인 문서에서 열 수 있는 이전 생성본이 없습니다.</p>}
      <button className="secondary" disabled={!available || disabled || pending || sending} onClick={start}>코드 생성 다시 요청</button>
    </section>;
  }
  return <div className="approval-action">
    <h3>코드 생성</h3>
    <p className="muted">승인 문서에 따라 Python 또는 Node 표준 라이브러리 환경으로 앱·테스트와 HTML·CSS·JS 화면을 생성합니다. 현재는 메모리 내 상태를 지원합니다.</p>
    {!available && <p className="muted">현재 개발 기준이 아닌 문서의 결과는 이전 생성 기록입니다.</p>}
    <button type="button" disabled={!available || disabled || pending || sending} onClick={start}>
      {pending || sending ? '코드 생성 중…' : '승인 문서로 코드 생성'}
    </button>
    {error && <p className="failure" role="alert">{error}</p>}
    {rows.map(row => <div key={row.id}>
      <p>생성본 {row.id} · 문서 v{row.document_version} · {row.status === 'pending' ? '생성 중' : row.status === 'completed' ? '생성됨' : `생성 실패: ${failureMessages[row.error] ?? '오류를 확인하세요.'}`}</p>
      {row.status === 'completed' && <>
        <p>기술 선택 · {row.implementation?.runtime ?? '기존 Python 생성본'}</p>
        {row.implementation?.interface && <p>앱 형식 · {row.implementation.interface === 'http-api' ? 'HTTP API' : '웹 화면 (HTML·CSS·JS)'}</p>}
        <p>{row.implementation?.reason ?? '기술 선택 이유가 기록되기 전의 생성본입니다.'}</p>
        <button type="button" className="secondary" onClick={() => download(row.id)}>생성 파일 다운로드</button>
        <ExecutionRuns projectId={projectId} generation={row} available={available} disabled={disabled || pending || sending} />
        <VerificationRuns projectId={projectId} generation={row} available={available} disabled={disabled || pending || sending} />
        <Delivery projectId={projectId} generation={row} available={available} disabled={disabled || pending || sending}
          onPreview={() => onPreview(row.id)} onOpenGeneration={onPreview} />
      </>}
    </div>)}
  </div>;
}
