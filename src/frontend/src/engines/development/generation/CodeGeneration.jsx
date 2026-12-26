import React, { useCallback, useEffect, useState } from 'react';
import { api, jsonRequest, readSaved, removeSaved, save } from '../../../platform/shared/api.js';
import { newRequestId } from '../../../platform/shared/request-id.js';
import Delivery from '../../qa/delivery/Delivery.jsx';
import QaGate from '../../qa/next/QaGate.jsx';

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

export default function CodeGeneration({ projectId, document, available, disabled, stage, previewGeneration, onPreview, onNavigate }) {
  const [loaded, setLoaded] = useState(false);
  const [loadError, setLoadError] = useState('');
  const [rows, setRows] = useState([]);
  const [error, setError] = useState('');
  const [sending, setSending] = useState(false);
  const [evidenceGeneration, setEvidenceGeneration] = useState(null);
  const load = useCallback(async () => {
    try {
      const result = await api(`/api/projects/${projectId}/generations`);
      setRows(result.generations.filter(row => row.document_id === document.id));
      setLoaded(true); setLoadError('');
    } catch (failure) { setLoadError(failure.message); }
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
  if (stage === 4) {
    const generation = rows.find(row => row.id === previewGeneration);
    return generation ? <Delivery key={generation.id} projectId={projectId} generation={generation}
      available={available} disabled={disabled} workspace
      onFixed={onPreview}
      onInspection={() => { setEvidenceGeneration(generation.id); onNavigate(3); }} />
      : <><h1>미리보기</h1><p role="status">미리보기의 생성본을 확인하고 있습니다.</p></>;
  }
  const latest = rows[0];
  const target = rows.find(row => row.status === 'completed');
  const evidence = rows.find(row => row.id === evidenceGeneration);
  const verificationTarget = evidence ?? target;
  const canPreview = !!target && available && !loadError;
  const failed = latest?.status === 'failed';
  const generating = pending || sending;
  return <>
    <h1>{failed ? '최신 생성 실패' : generating ? '코드 생성 중' : canPreview
      ? '앱을 미리보기로 열 수 있어요' : '생성·검사'}</h1>
    {!loaded && !loadError && <p role="status">생성 상태를 확인하고 있습니다.</p>}
    {latest && <p>승인 문서 v{document.version} · 생성본 {latest.id.slice(0, 8)}</p>}
    {failed && <p className="failure">{failureMessages[latest.error] ?? '코드 생성을 완료하지 못했습니다.'}</p>}
    {failed && !canPreview && <p>이 승인 문서에서 열 수 있는 이전 생성본이 없습니다.</p>}
    {loaded && !available && <p>현재 승인 문서에서 생성과 미리보기를 진행할 수 있습니다.</p>}
    {(error || loadError) && <p role="alert" className="failure">{error || loadError}</p>}
    {verificationTarget && (canPreview || evidence) && <QaGate generations={rows} key={`verification-${verificationTarget.id}`}
      projectId={projectId} generation={verificationTarget} available={available} showRecord={!!evidence}
      disabled={disabled || generating} />}
    {loaded && available && (!latest || failed) && <button type="button" className={canPreview ? 'secondary' : undefined}
      disabled={disabled || generating || !!loadError} onClick={start}>{failed ? '코드 생성 다시 요청' : '승인 문서로 코드 생성'}</button>}
    {canPreview && <Delivery key={`delivery-${target.id}`} projectId={projectId} generation={target} available={available}
      disabled={disabled || generating}
      launchLabel={latest.id === target.id ? '미리보기 열기' : `이전 버전 미리보기 열기 · 생성본 ${target.id.slice(0, 8)}`}
      onPreview={() => { setEvidenceGeneration(null); onPreview(target.id); }} />}
  </>;
}
