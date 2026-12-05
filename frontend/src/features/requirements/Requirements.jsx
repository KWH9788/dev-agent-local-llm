import React, { useCallback, useEffect, useRef, useState } from 'react';
import { api, elapsedSeconds, jsonRequest, readSaved, save, removeSaved } from '../../shared/api.js';
import { newRequestId } from '../../shared/request-id.js';
import RequirementsEditor from './RequirementsEditor.jsx';
import CodeGeneration, { reserveGeneration } from '../generation/CodeGeneration.jsx';
import Markdown from '../../shared/Markdown.jsx';
import ApprovalAction from './ApprovalAction.jsx';

const errors = {
  configuration: '모델 연결 설정을 확인해야 합니다.',
  unavailable: '모델 응답을 받지 못했습니다.',
  timeout: '모델의 초안 작성 시간이 초과됐습니다. 새 초안을 생성할 수 있습니다.',
  response_truncated: '모델의 초안 응답이 길이 한도에서 중단됐습니다. 미완성 초안은 생성 실패로 기록됐습니다.',
  model_preparation_failed: '모델 자동 준비에 실패해 초안을 생성하지 못했습니다. 기존 기록은 보존됩니다.',
  model_preparation_timeout: '모델 준비 대기 시간이 초과됐습니다. 기존 기록은 보존됩니다.',
  model_preparation_interrupted: '모델 준비 서비스가 재시작돼 초안 생성이 중단됐습니다.',
  model_manager_unavailable: '모델 자동 준비 서비스에 연결할 수 없습니다.',
  model_manager_configuration: '모델 자동 준비 서비스의 연결 설정을 확인해야 합니다.',
  invalid_document: '모델 응답이 초안 형식에 맞지 않습니다. 대화를 보완한 뒤 새 초안을 생성해 주세요.',
  interrupted: '초안 생성이 중단됐습니다. 새 초안을 생성할 수 있습니다.',
};
const statuses = { completed: '생성됨 · 승인 전', pending: '생성 중', failed: '생성 실패' };
const stateLabel = row => row.approved_at ? '승인됨' : statuses[row.status];
const kinds = { normal: '정상', exception: '예외', permission: '권한' };
const stages = { interview: '인터뷰', awaiting_approval: '승인 대기', implementation_ready: '구현 가능' };

function Items({ items, empty = '확인된 내용 없음' }) {
  return items.length ? <ul>{items.map((item, index) => <li key={index}><Markdown>{item}</Markdown></li>)}</ul> : <p className="muted">{empty}</p>;
}

export default function Requirements({
  projectId, stage, correction, setCorrection, disabled, onBusy, onFollowUp, onNavigate, onAvailability, latestSequence,
}) {
  const key = `requirements-${projectId}-outbox`;
  const [rows, setRows] = useState([]);
  const [document, setDocument] = useState(null);
  const [loaded, setLoaded] = useState(false);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState('');
  const [review, setReview] = useState(null);
  const [workflowStage, setWorkflowStage] = useState(null);
  const [editing, setEditing] = useState(null);
  const [previewGeneration, setPreviewGeneration] = useState(null);
  const [returnItem, setReturnItem] = useState(null);
  const reviewItems = useRef(new Map());
  const availableStage = previewGeneration ? 4 : review?.approval ? 3 : rows.length ? 2 : 1;
  useEffect(() => onAvailability(availableStage), [availableStage, onAvailability]);
  useEffect(() => {
    if (stage !== 2 || !returnItem || !document || selected.current !== document.id) return;
    const item = reviewItems.current.get(returnItem);
    if (item) {
      item.open = true;
      item.querySelector('summary').focus();
    }
    setReturnItem(null);
  }, [stage, returnItem, document]);
  const [confirmed, setConfirmed] = useState(false);
  const [acting, setActing] = useState(false);
  const [loadError, setLoadError] = useState('');
  const selected = useRef(null);
  const outbox = useRef(readSaved(key, null));
  const active = useRef(true);
  const version = useRef(0);
  const load = useCallback(async () => {
    const current = ++version.current;
    try {
      const data = await api(`/api/projects/${projectId}/requirements`);
      if (!active.current || current !== version.current) return;
      if (outbox.current && data.drafts.some(row => row.id === outbox.current.request_id)) {
        outbox.current = null; removeSaved(key);
      }
      const id = selected.current ?? data.drafts[0]?.id;
      const [detail, checked] = id ? await Promise.all([
        api(`/api/projects/${projectId}/requirements/${id}`),
        api(`/api/projects/${projectId}/requirements/${id}/review`),
      ]) : [null, null];
      if (!active.current || current !== version.current) return;
      selected.current = id;
      setRows(data.drafts); setDocument(detail); setReview(checked); setWorkflowStage(data.workflow_stage);
      setLoaded(true); setLoadError('');
    } catch (failure) {
      if (active.current && current === version.current) { setLoaded(false); setLoadError(failure.message); }
    }
  }, [projectId, key]);
  useEffect(() => {
    active.current = true; load();
    const timer = setInterval(load, 2500);
    return () => { active.current = false; clearInterval(timer); ++version.current; };
  }, [load]);
  useEffect(() => { setConfirmed(false); }, [document?.id, review?.latest_version, review?.blockers.join('|')]);
  const pending = rows.some(row => row.status === 'pending');
  useEffect(() => { onBusy(sending || pending || acting); }, [onBusy, sending, pending, acting]);
  async function generate() {
    if (disabled || sending || pending || acting || editing || !loaded) return;
    const payload = outbox.current ?? { request_id: newRequestId() };
    outbox.current = payload; save(key, payload);
    setSending(true); setError(''); selected.current = null;
    onNavigate(2);
    try {
      const result = await api(`/api/projects/${projectId}/requirements`, {
        ...jsonRequest('POST', payload), signal: AbortSignal.timeout(750000),
      });
      if (!active.current) return;
      selected.current = result.id;
      await load();
    } catch (failure) {
      if (active.current) setError(failure.name === 'TimeoutError' ? '응답 확인 시간이 초과됐습니다. 저장 여부를 확인한 뒤 같은 요청을 다시 확인할 수 있습니다.' : failure.message);
    } finally { if (active.current) setSending(false); }
  }
  async function approve() {
    if (!confirmed || !review?.can_approve || disabled || acting || editing) return;
    setActing(true); setError('');
    try {
      await api(`/api/projects/${projectId}/requirements/${document.id}/approval`, jsonRequest('POST', { version: document.version, confirmed }));
      await reserveGeneration(projectId, document);
      if (active.current) onNavigate(3);
    } catch (failure) {
      if (active.current) setError(failure.message);
    } finally {
      await load();
      if (active.current) setActing(false);
    }
  }
  function editDocument(feedbackNote) {
    if (disabled || pending || sending || acting || editing || !document?.content) return;
    setConfirmed(false);
    setEditing({ document, latestVersion: review.latest_version, feedbackNote });
    onNavigate(2);
  }
  const content = document?.content;
  const currentRow = rows.find(row => row.id === document?.id);
  const outdated = document?.source_turns.at(-1)?.sequence < latestSequence;
  function returnToRequirement(saved) {
    if (saved) {
      setPreviewGeneration(null);
      selected.current = saved.id;
      setDocument(saved);
      setReview(null);
      load();
    }
    setReturnItem(correction.item.id);
    setCorrection(null);
    onNavigate(2);
  }
  if (stage === 1 && correction) return <Correction key={correction.item.id} projectId={projectId}
    correction={correction} onBusy={setActing} onReturn={returnToRequirement} />;
  if (stage === 1) return <div className="conversation-tools" aria-label="요구사항 분석 요청">
    <div className="actions">
      <button disabled={disabled || sending || pending || acting || !!editing || !loaded || !latestSequence} onClick={generate}>
        {sending || pending ? '초안 생성 중…' : outbox.current ? '이전 생성 요청 다시 확인' : '새 초안 생성'}
      </button>
      {!!rows.length && <button className="secondary" onClick={() => onNavigate(2)}>분석 결과 보기</button>}
    </div>
    {loadError && <p className="failure" role="alert">{loadError}</p>}
  </div>;
  if (stage >= 3 && document) return <>
    <h1>{stage === 3 ? '코드 생성·디버깅 상태' : '웹앱 미리보기'}</h1>
    {loadError && <p className="failure" role="alert">{loadError}</p>}
    <CodeGeneration key={document.id} projectId={projectId} document={document}
      available={loaded && !!review?.available_for_implementation} disabled={disabled || acting}
      onRevise={editDocument} stage={stage} previewGeneration={previewGeneration}
      onPreview={id => { setPreviewGeneration(id); onNavigate(4); }}
      onOpenGeneration={id => {
        onNavigate(3);
        requestAnimationFrame(() => window.document.getElementById(`delivery-${id}`)?.scrollIntoView());
      }} />
  </>;
  return <>
    <h1>요구사항 분석 결과</h1>
    <section aria-label="요구사항 문서" aria-busy={sending || pending || acting}>
      {loaded && stages[workflowStage] && <p role="status">프로젝트 단계 · {stages[workflowStage]}</p>}
      {(error || loadError) && <p className="failure" role="alert">{error || loadError}</p>}
      {!loaded && <p role="status">초안 저장소를 확인하고 있습니다.</p>}
      {loaded && !rows.length && (sending
        ? <p role="status">모델이 초안을 작성하고 있습니다.</p>
        : <p className="muted">저장된 초안이 없습니다.</p>)}
      {!!rows.length && <div className="draft-picker"><label htmlFor="draft-version">초안 버전</label>
        <select id="draft-version" value={document?.id ?? ''} disabled={!!editing || acting} onChange={event => { selected.current = event.target.value; setPreviewGeneration(null); load(); }}>
          {rows.map(row => <option key={row.id} value={row.id}>v{row.version} · {stateLabel(row)}</option>)}
        </select></div>}
      {loaded && document && <div className="requirement-document">
        <h3>요구사항 문서 v{document.version} · {stateLabel(currentRow ?? document)}</h3>
        <p className="muted">작성 {new Date(document.created_at).toLocaleString()} · 원본 대화 {document.source_turns.length}개</p>
        {document.parent_id && <p className="muted">v{rows.find(row => row.id === document.parent_id)?.version}에서 편집 · 변경 이유: {document.change_note}</p>}
        {editing && <RequirementsEditor key={editing.document.id} projectId={projectId} document={editing.document}
          baseLatestVersion={editing.latestVersion} latestVersion={rows[0]?.version} feedbackNote={editing.feedbackNote}
          disabled={disabled || sending || pending} onBusy={setActing}
          onSaved={saved => { selected.current = saved.id; setPreviewGeneration(null); setEditing(null); load(); }} onCancel={() => setEditing(null)} />}
        {outdated && <p className="failure">이 초안에 반영되지 않은 새 대화가 있습니다. 검토 후 새 버전을 생성하세요.</p>}
        {document.status === 'pending' && <p role="status">모델이 초안을 작성하고 있습니다. 새로고침 후에도 진행 상태를 확인할 수 있습니다.</p>}
        {document.status === 'failed' && <p className="failure" role="alert">{errors[document.error] ?? '초안 생성에 실패했습니다.'}</p>}
        {document.origin === 'model' && document.finished_at && <p className="muted">초안 처리 시간 {elapsedSeconds(document)}초</p>}
        {content && <>
          <h3>앱 목적</h3><Markdown>{content.purpose}</Markdown>
          <h3>핵심 동작</h3><Items items={content.requirements.map(item => item.title)} />
          <p>미정 {content.open_questions.length}건</p>
          <details><summary>역할·권한과 범위</summary>
          {content.roles.length ? content.roles.map((role, index) => <div key={index}><strong>{role.name}</strong><Items items={role.permissions} empty="권한 미정" /></div>) : <p className="muted">역할·권한 미정</p>}
          <h3>포함 범위</h3><Items items={content.in_scope} />
          <h3>제외 범위</h3><Items items={content.out_of_scope} /></details>
          <h3>요구사항과 확인 시나리오</h3>
          <p className="muted">편집으로 이어진 문서에서는 기존 요구사항 ID를 유지합니다. 모델이 새로 생성한 문서의 같은 번호는 별도로 검토해야 합니다.</p>
          {!content.requirements.length && <p className="muted">확인된 요구사항 없음</p>}
          {content.requirements.map(requirement => <article key={requirement.id}>
            <details className="analysis-card" ref={node => {
              if (node) reviewItems.current.set(requirement.id, node);
              else reviewItems.current.delete(requirement.id);
            }}>
            <summary>{requirement.id} · {requirement.title}</summary>
            <Markdown>{requirement.description}</Markdown>
            <button type="button" className="secondary" disabled={disabled || pending || sending || acting || !!editing || !review}
              onClick={() => { setCorrection({ item: requirement, document, latest: review.latest_version }); onNavigate(1); }}>이 내용 수정</button>
            {!requirement.scenarios.length && <p className="muted">확인 시나리오 미정</p>}
            {requirement.scenarios.map((scenario, index) => <div key={index}>
              <strong>{kinds[scenario.kind]} 시나리오</strong><Items items={scenario.steps} />
              <strong>기대 결과</strong><Markdown>{scenario.expected}</Markdown>
              {scenario.http_checks && <div><strong>승인 대상 HTTP 세부 검사</strong>{scenario.http_checks.map(check => <details key={check.id}>
                <summary>{check.id} · {check.request.method} {check.request.path} → {check.request.expected.status}</summary>
                <p>원문 근거: {check.source}</p><pre>{JSON.stringify(check.request, null, 2)}</pre>
              </details>)}</div>}
            </div>)}
          </details></article>)}
          <h3>미정 사항·추가 질문</h3>
          {content.open_questions.length ? <ul>{content.open_questions.map((question, index) => <li key={index}>
            <Markdown>{question}</Markdown>
            {document.id === rows[0]?.id && <button type="button" className="secondary"
              disabled={disabled || pending || sending || acting || !!editing} onClick={() => onFollowUp(question)}>인터뷰에서 답하기</button>}
          </li>)}</ul> : <p className="muted">기록된 추가 질문이 없습니다. 누락된 내용이 있는지 검토해 주세요.</p>}
        </>}
        {review && <div className="approval-review" aria-label="승인 전 확인">
          <h3>승인 전 확인</h3>
          {review.approval && <p className="healthy">v{review.approval.version} 승인 기록 · 초기 운영자(고객 대행) · {new Date(review.approval.approved_at).toLocaleString()}</p>}
          {!!review.blockers.length && <><p>다음 항목을 보완해야 현재 개발 기준으로 사용할 수 있습니다.</p><Items items={review.blockers} /></>}
          {!review.blockers.length && <p>형식·누락 검사를 통과했습니다. 내용의 정확성과 업무 규칙은 직접 검토해 주세요.</p>}
          {review.available_for_implementation && <p className="healthy">이 버전을 현재 승인본으로 조회할 수 있습니다.</p>}
          <button type="button" className="secondary" disabled={disabled || pending || sending || acting || !!editing || !content}
            onClick={() => editDocument()}>이 버전 편집</button>
          <ApprovalAction version={document.version} review={review} confirmed={confirmed}
            disabled={acting || disabled || pending || sending} editing={!!editing} onConfirm={setConfirmed} onApprove={approve} />
          {review.approval && <button type="button" className="secondary" disabled={acting || !!editing}
            onClick={() => onNavigate(3)}>코드 생성·디버깅 상태 보기</button>}
        </div>}
        <details><summary>초안에 사용한 원본 대화</summary>{document.source_turns.map(turn => <article key={turn.sequence}>
          <strong>대화 #{turn.sequence} · 나</strong><Markdown>{turn.content}</Markdown><strong>인터뷰 담당자</strong><Markdown>{turn.answer}</Markdown>
        </article>)}</details>
      </div>}
    </section>
  </>;
}


function Correction({ projectId, correction, onBusy, onReturn }) {
  const [replacement, setReplacement] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const request = useRef(null);
  async function submit(event) {
    event.preventDefault();
    const description = replacement.trim();
    if (!description || description === correction.item.description || busy) return;
    if (request.current?.description !== description) request.current = { description, id: newRequestId() };
    const { document, latest, item } = correction;
    const content = { ...document.content, requirements: document.content.requirements.map(requirement =>
      requirement.id === item.id ? { ...requirement, description } : requirement) };
    setBusy(true);
    onBusy(true);
    setError('');
    try {
      const saved = await api(`/api/projects/${projectId}/requirements/${document.id}/revisions`, jsonRequest('POST', {
        request_id: request.current.id, base_version: document.version, expected_latest_version: latest,
        change_note: `${item.id} 업무 규칙 수정`, content,
      }));
      onReturn(saved);
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
      onBusy(false);
    }
  }
  return <>
    <h1>요구사항 대화</h1>
    <section aria-label="수정할 문장">
      <h2>{correction.item.title}</h2>
      <Markdown>{correction.item.description}</Markdown>
    </section>
    <form onSubmit={submit}>
      <label htmlFor="replacement">바꿀 문장</label>
      <textarea id="replacement" autoFocus maxLength={4000} value={replacement} onChange={event => setReplacement(event.target.value)} disabled={busy} />
      {error && <p className="failure" role="alert">{error}</p>}
      <div className="actions">
        <button disabled={busy || !replacement.trim() || replacement.trim() === correction.item.description}>수정하고 돌아가기</button>
        <button type="button" className="secondary" disabled={busy} onClick={() => onReturn()}>취소</button>
      </div>
    </form>
  </>;
}
