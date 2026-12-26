import React, { useCallback, useEffect, useRef, useState } from 'react';
import { api, jsonRequest, readSaved, save, removeSaved } from '../../../platform/shared/api.js';
import { newRequestId } from '../../../platform/shared/request-id.js';
import CodeGeneration, { reserveGeneration } from '../../development/generation/CodeGeneration.jsx';
import Markdown from '../../../platform/shared/Markdown.jsx';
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
const kinds = { normal: '정상', exception: '예외', permission: '권한' };

function Items({ items, empty = '확인된 내용 없음' }) {
  return items.length ? <ul>{items.map((item, index) => <li key={index}><Markdown>{item}</Markdown></li>)}</ul> : <p className="muted">{empty}</p>;
}

export default function Requirements({
  projectId, stage, correction, setCorrection, disabled, onBusy, onFollowUp, onNavigate, onAvailability, latestSequence, answering, children,
}) {
  const key = `requirements-${projectId}-outbox`;
  const [rows, setRows] = useState([]);
  const [document, setDocument] = useState(null);
  const [loaded, setLoaded] = useState(false);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState('');
  const [review, setReview] = useState(null);
  const [previewGeneration, setPreviewGeneration] = useState(null);
  const [returnItem, setReturnItem] = useState(null);
  const reviewItems = useRef(new Map());
  const heading = useRef(null);
  const focusVersion = useRef(null);
  const approvalHeading = useRef(null);
  const focusApproval = useRef(null);
  useEffect(() => {
    if (stage !== 2 || !document || focusApproval.current !== document.id || !approvalHeading.current) return;
    focusApproval.current = null;
    approvalHeading.current.focus();
  }, [stage, document, loaded]);
  const historical = !!document && !!rows.length && rows[0].id !== document.id;
  useEffect(() => {
    if (stage !== 2 || !document || focusVersion.current !== document.id) return;
    focusVersion.current = null;
    heading.current?.focus();
  }, [stage, document]);
  const availableStage = !historical && previewGeneration ? 4 : !historical && review?.approval ? 3 : rows.length ? 2 : 1;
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
      setRows(data.drafts); setDocument(detail); setReview(checked);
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
  const pending = rows.some(row => row.status === 'pending');
  useEffect(() => { onBusy(sending || pending || acting); }, [onBusy, sending, pending, acting]);
  async function generate(returnToApproval = false) {
    if (disabled || sending || pending || acting || !loaded) return;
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
      if (returnToApproval) focusApproval.current = result.id;
      await load();
    } catch (failure) {
      if (active.current) setError(failure.name === 'TimeoutError' ? '응답 확인 시간이 초과됐습니다. 저장 여부를 확인한 뒤 같은 요청을 다시 확인할 수 있습니다.' : failure.message);
    } finally { if (active.current) setSending(false); }
  }
  async function approve() {
    if (!review?.can_approve || historical || disabled || acting || pending) return;
    setActing(true); setError('');
    try {
      await api(`/api/projects/${projectId}/requirements/${document.id}/approval`, jsonRequest('POST', { version: document.version, confirmed: true }));
      await reserveGeneration(projectId, document);
      if (active.current) onNavigate(3);
    } catch (failure) {
      if (active.current) setError(failure.message);
    } finally {
      await load();
      if (active.current) setActing(false);
    }
  }
  const content = document?.content;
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
  if (stage === 1) return <>
    <div className="screen-heading">
      <h1>요구사항 대화</h1>
      <div className="conversation-tools" aria-label="요구사항 분석 요청">
        <div className="actions">
          <button disabled={disabled || sending || pending || acting || !loaded || !latestSequence || answering} onClick={() => generate()}>
            {sending || pending ? '초안 생성 중…' : outbox.current ? '이전 생성 요청 다시 확인' : '지금까지 정리하기'}
          </button>
        </div>
      </div>
    </div>
    {loadError && <p className="failure" role="alert">{loadError}</p>}
    {children}
  </>;
  if (stage >= 3 && document) return <>
    {loadError && <p className="failure" role="alert">{loadError}</p>}
    <CodeGeneration key={document.id} projectId={projectId} document={document}
      available={loaded && !!review?.available_for_implementation} disabled={disabled || acting}
      stage={stage} previewGeneration={previewGeneration} onNavigate={onNavigate}
      onPreview={id => { setPreviewGeneration(id); onNavigate(4); }} />
  </>;
  return <>
    <h1 ref={heading} tabIndex={-1}>요구사항 분석{document && ` · v${document.version}`}</h1>
    <div className="requirements-screen" aria-label="요구사항 문서" aria-busy={sending || pending || acting}>
      {(error || loadError) && <p className="failure" role="alert">{error || loadError}</p>}
      {!loaded && <p role="status">초안 저장소를 확인하고 있습니다.</p>}
      {loaded && !rows.length && (sending
        ? <p role="status">모델이 초안을 작성하고 있습니다.</p>
        : <p className="muted">저장된 초안이 없습니다.</p>)}
      {loaded && document && <div className="requirement-document">
        {outdated && <p className="failure">이 초안에 반영되지 않은 새 대화가 있습니다. 검토 후 새 버전을 생성하세요.</p>}
        {document.status === 'pending' && <p role="status">모델이 초안을 작성하고 있습니다. 새로고침 후에도 진행 상태를 확인할 수 있습니다.</p>}
        {document.status === 'failed' && <p className="failure" role="alert">{errors[document.error] ?? '초안 생성에 실패했습니다.'}</p>}
        {content && <>
          <section className="analysis-overview" aria-label="분석 개요">
            <small>앱 목표</small><Markdown>{content.purpose}</Markdown>
            <p><strong>핵심 동작</strong> · {content.requirements.map(item => item.title).join(' · ') || '미정'}</p>
            <small>미정 {content.open_questions.length}건</small>
          </section>
          <details><summary>역할·권한과 범위</summary>
          {content.roles.length ? content.roles.map((role, index) => <div key={index}><strong>{role.name}</strong><Items items={role.permissions} empty="권한 미정" /></div>) : <p className="muted">역할·권한 미정</p>}
          <h3>포함 범위</h3><Items items={content.in_scope} />
          <h3>제외 범위</h3><Items items={content.out_of_scope} /></details>
          {!content.requirements.length && <p className="muted">확인된 요구사항 없음</p>}
          {content.requirements.map(requirement => <article key={requirement.id}>
            <details className="analysis-card" ref={node => {
              if (node) reviewItems.current.set(requirement.id, node);
              else reviewItems.current.delete(requirement.id);
            }}>
            <summary>{requirement.id} · {requirement.title}</summary>
            <Markdown>{requirement.description}</Markdown>
            {!historical && <button type="button" className="secondary" disabled={disabled || pending || sending || acting || !review}
              onClick={() => { setCorrection({ item: requirement, document, latest: review.latest_version }); onNavigate(1); }}>이 내용 수정</button>}
            {!requirement.scenarios.length && <p className="muted">확인 시나리오 미정</p>}
            {requirement.scenarios.map((scenario, index) => <div key={index}>
              <strong>{kinds[scenario.kind]} 시나리오</strong><Items items={scenario.steps} />
              <strong>기대 결과</strong><Markdown>{scenario.expected}</Markdown>
            </div>)}
          </details></article>)}
        </>}
        {review && <section className="approval-review" aria-labelledby="approval-heading">
          <h2 id="approval-heading" ref={approvalHeading} tabIndex={-1}>
            버전 {document.version} · 미정 {content?.open_questions.length ?? 0}건
          </h2>
          {content?.open_questions.map((question, index) => <div key={index}>
            <Markdown>{question}</Markdown>
            {!historical && <button className="secondary" disabled={disabled || pending || sending || acting}
              onClick={() => onFollowUp({
                question, version: document.version,
                onAnswered: () => generate(true),
                onCancel: () => { focusApproval.current = document.id; onNavigate(2); },
              })}>대화에서 답하기</button>}
          </div>)}
          {!!review.blockers.length && <Items items={review.blockers} />}
          {historical ? <p className="muted">이전 분석 기록</p>
            : <ApprovalAction review={review} disabled={acting || disabled || pending || sending} onApprove={approve} />}
        </section>}
        <nav className="version-pages" aria-label="분석 버전 페이지">
          {[...rows].reverse().map(row => <button key={row.id} type="button" className="secondary"
            aria-label={`버전 ${row.version}`} aria-current={row.id === document.id ? 'page' : undefined}
            disabled={acting} onClick={() => {
              if (row.id === document.id) return;
              focusVersion.current = row.id;
              selected.current = row.id;
              setPreviewGeneration(null);
              load();
            }}>v{row.version}</button>)}
        </nav>
      </div>}
    </div>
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
