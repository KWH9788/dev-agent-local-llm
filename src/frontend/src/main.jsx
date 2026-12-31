import React, { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { newRequestId } from './platform/shared/request-id.js';
import Dashboard from './platform/dashboard/Dashboard.jsx';
import QaConsole from './engines/qa/next/QaConsole.jsx';
import QaGate from './engines/qa/next/QaGate.jsx';
import Delivery from './engines/qa/delivery/Delivery.jsx';
import CodeGeneration, { reserveGeneration } from './engines/development/generation/CodeGeneration.jsx';
import Requirements from './engines/requirements/specification/Requirements.jsx';
import Markdown from './platform/shared/Markdown.jsx';
import { api, jsonRequest, readSaved, save, removeSaved } from './platform/shared/api.js';
import './style.css';

const errors = {
  configuration: '모델 연결 설정을 확인해야 합니다.',
  unavailable: '모델 응답을 받지 못했습니다. 연결 상태를 확인한 뒤 다시 질문해 주세요.',
  timeout: '모델 응답 시간이 초과됐습니다. 같은 질문을 다시 보낼 수 있습니다.',
  response_truncated: '모델 답변이 길이 한도에서 중단됐습니다. 미완성 답변은 완료로 저장하지 않았습니다. 질문 다시 입력 후 전송하면 새로 요청합니다.',
  model_preparation_failed: '모델 자동 준비에 실패했습니다. 질문은 보존됐으며 운영 확인이 필요합니다.',
  model_preparation_timeout: '모델 준비 대기 시간이 초과됐습니다. 질문은 보존됐습니다.',
  model_preparation_interrupted: '모델 준비 서비스가 재시작돼 요청이 중단됐습니다. 질문은 보존됐습니다.',
  model_manager_unavailable: '모델 자동 준비 서비스에 연결할 수 없습니다. 운영 확인이 필요합니다.',
  model_manager_configuration: '모델 자동 준비 서비스의 연결 설정을 확인해야 합니다.',
  interrupted: '서버 작업이 중단됐습니다. 입력 내용은 보관되어 있습니다.',
};

function App() {
  const [projects, setProjects] = useState(null);
  const [selected, setSelected] = useState(null);
  const [title, setTitle] = useState(() => readSaved('project-create-request', null)?.title ?? '');
  const createDialog = useRef(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [listError, setListError] = useState('');
  const creation = useRef(readSaved('project-create-request', null));
  const listVersion = useRef(0);
  useEffect(() => {
    if (selected) return;
    let active = true;
    async function load() {
      const current = ++listVersion.current;
      try {
        const data = await api('/api/projects');
        if (active && current === listVersion.current) { setProjects(data.projects); setListError(''); }
      } catch { if (active && current === listVersion.current) setListError('프로젝트 목록을 불러오지 못했습니다. 잠시 후 다시 확인하세요.'); }
    }
    load();
    const timer = setInterval(load, 5000);
    return () => { active = false; clearInterval(timer); };
  }, [selected]);
  async function create(event) {
    event.preventDefault();
    if (busy || !title.trim()) return;
    const request = creation.current?.title === title.trim() ? creation.current
      : { request_id: newRequestId(), title: title.trim() };
    creation.current = request;
    save('project-create-request', request);
    setBusy(true); setError('');
    try {
      const project = await api('/api/projects', jsonRequest('POST', request));
      creation.current = null; removeSaved('project-create-request');
      setTitle(''); setSelected(project);
    } catch (failure) { setError(failure.message); }
    finally { setBusy(false); }
  }
  if (selected) return <Chat key={selected.id} projectId={selected.id} onBack={() => { setSelected(null); setError(''); }} />;
  return <main className="research-workspace">
    <header className="research-banner">
      <strong>연구실</strong>
      <a className="qa-entry" href="/qa-next">독립 QA 열기</a>
    </header>
    <div className="screen-heading">
      <h1>작업할 채팅</h1>
      <button type="button" onClick={() => { setError(''); createDialog.current.showModal(); }}>새 채팅</button>
    </div>
    {listError && <p className="failure" role="alert">{listError}</p>}
    {projects === null ? !listError && <p role="status">프로젝트를 확인하고 있습니다.</p>
      : !projects.length ? <p className="muted">저장된 채팅이 없습니다.</p>
        : projects.map(project => <article className="project-card" key={project.id} aria-label={project.title}>
          <div>
            <h2>{project.title}</h2>
            <p className="muted">{project.recent_message?.replace(/\s+/g, ' ') || '첫 요구사항을 입력하세요'}</p>
          </div>
          <button className="secondary" onClick={() => setSelected(project)}>대화 열기</button>
        </article>)}
    <dialog ref={createDialog} aria-labelledby="create-title" onCancel={event => { if (busy) event.preventDefault(); }}>
      <h2 id="create-title">새 프로젝트</h2>
      <form onSubmit={create}>
        <label htmlFor="project-title">프로젝트 이름</label>
        <input id="project-title" value={title} onChange={event => setTitle(event.target.value)} maxLength={100} autoFocus required disabled={busy} />
        {error && <p className="failure" role="alert">{error}</p>}
        <div className="actions"><button disabled={busy || !title.trim()}>{busy ? '처리 중…' : '채팅 시작'}</button>
          <button type="button" className="secondary" disabled={busy} onClick={() => createDialog.current.close()}>취소</button></div>
      </form>
    </dialog>
  </main>;
}

function Chat({ projectId, onBack }) {
  const draftKey = `interview-${projectId}-draft`;
  const outboxKey = `interview-${projectId}-outbox`;
  const [history, setHistory] = useState(null);
  const [stage, setStage] = useState(1);
  const [documentStage, setAvailableStage] = useState(1);
  const [previewGeneration, setPreviewGeneration] = useState(null);
  const availableStage = documentStage === 3 && previewGeneration ? 4 : documentStage;
  const [correction, setCorrection] = useState(null);
  const chatLog = useRef(null);
  const atLatest = useRef(true);
  const [showLatest, setShowLatest] = useState(false);
  const analysis = stage !== 1;
  function scrollToLatest() {
    const log = chatLog.current;
    if (log) log.scrollTop = log.scrollHeight;
    atLatest.current = true;
    setShowLatest(false);
  }
  function trackScroll() {
    const log = chatLog.current;
    atLatest.current = log.scrollHeight - log.clientHeight - log.scrollTop <= 2;
    setShowLatest(!atLatest.current);
  }
  useLayoutEffect(() => {
    if (!chatLog.current) return;
    if (atLatest.current) scrollToLatest();
    else trackScroll();
  }, [history, stage, correction]);
  function navigate(next) {
    if (next === 1) atLatest.current = true;
    window.scrollTo(0, 0);
    setStage(next);
  }
  const [draft, setDraft] = useState(() => readSaved(draftKey, projectId === 1 ? readSaved('interview-draft', '') : ''));
  const [sending, setSending] = useState(false);
  const [documentBusy, setDocumentBusy] = useState(false);
  const [error, setError] = useState('');
  const [loadError, setLoadError] = useState('');
  const [loaded, setLoaded] = useState(false);
  const outbox = useRef(readSaved(outboxKey, projectId === 1 ? readSaved('interview-outbox', null) : null));
  const version = useRef(0);
  const active = useRef(true);
  const load = useCallback(async () => {
    if (!active.current) return;
    const current = ++version.current;
    try {
      const data = await api(`/api/projects/${projectId}/interview`);
      if (!active.current || current !== version.current) return;
      setHistory(data); setLoaded(true); setLoadError('');
      const saved = outbox.current;
      if (saved && data.turns.some(turn => turn.request_id === saved.request_id)) {
        outbox.current = null; save(outboxKey, null);
        setDraft(value => value.trim() === saved.content ? '' : value);
      }
    } catch (failure) {
      if (active.current && current === version.current) { setLoaded(false); setLoadError(failure.message); }
    }
  }, [projectId, outboxKey]);
  useEffect(() => {
    active.current = true; load();
    if (projectId === 1) {
      save(outboxKey, outbox.current); removeSaved('interview-draft'); removeSaved('interview-outbox');
    }
    const timer = setInterval(load, 2500);
    return () => { active.current = false; clearInterval(timer); ++version.current; };
  }, [load, projectId, outboxKey]);
  useEffect(() => { save(draftKey, draft); }, [draftKey, draft]);
  const pending = history?.turns.some(turn => turn.status === 'pending');
  const answerInput = useRef(null);
  const [followUp, setFollowUp] = useState(null);
  const [followUpAnswer, setFollowUpAnswer] = useState('');
  useEffect(() => {
    if (followUp) answerInput.current?.focus();
  }, [followUp]);
  function openFollowUp(question) {
    setFollowUpAnswer('');
    setError('');
    setFollowUp(question);
    navigate(1);
  }
  async function submit(event) {
    event.preventDefault();
    const answer = followUp ? followUpAnswer.trim() : draft.trim();
    if (!answer || sending || pending || documentBusy || !loaded) return;
    const content = followUp ? `질문: ${followUp.question.slice(0, 1800)}\n답변: ${answer}` : answer;
    const previous = outbox.current;
    const payload = previous?.content === content ? previous : { request_id: newRequestId(), content };
    outbox.current = payload; save(outboxKey, payload);
    setSending(true); setError('');
    try {
      const turn = await api(`/api/projects/${projectId}/interview/turns`, {
        ...jsonRequest('POST', payload), signal: AbortSignal.timeout(750000),
      });
      await load();
      if (followUp && turn.status === 'completed' && active.current) {
        setFollowUp(null);
        await followUp.onAnswered();
      }
    } catch (failure) {
      if (active.current) setError(failure.name === 'TimeoutError' ? '응답 확인 시간이 초과됐습니다. 저장된 기록을 확인한 뒤 다시 전송해 주세요.' : failure.message);
    } finally { if (active.current) setSending(false); }
  }
  return <main className={`research-workspace ${stage === 1 ? 'conversation-screen' : ''}`}>
    <header className="research-banner">
      <strong>연구실</strong><span>{history?.project?.title ?? '프로젝트 불러오는 중'}</span>
    </header>
    <nav className="workspace-header" aria-label="프로젝트 단계">
      <button className="secondary" onClick={onBack}>채팅 목록</button>
        {['대화', '요구사항 분석', '생성·검사', '미리보기'].map((name, index) =>
          <button type="button" key={name} className="secondary" disabled={index + 1 > availableStage || !!correction || !!followUp}
            aria-current={stage === index + 1 ? 'step' : undefined} onClick={() => navigate(index + 1)}>{name}</button>)}
    </nav>
    <Requirements projectId={projectId} stage={stage} correction={correction} setCorrection={setCorrection}
      disabled={!loaded || sending || !!pending} onBusy={setDocumentBusy} onFollowUp={openFollowUp} answering={!!followUp}
      onNavigate={navigate} onAvailability={setAvailableStage}
      onDocumentChange={() => setPreviewGeneration(null)}
      onApproved={async document => {
        await reserveGeneration(projectId, document);
        if (active.current) navigate(3);
      }}
      latestSequence={history?.turns.filter(turn => turn.status === 'completed').at(-1)?.sequence}
      renderImplementation={({ document, available, disabled: implementationDisabled }) => (
        <CodeGeneration key={document.id} projectId={projectId} document={document}
          available={available} disabled={implementationDisabled}
          stage={stage} previewGeneration={previewGeneration} onNavigate={navigate} onPreview={id => { setPreviewGeneration(id); navigate(4); }}
          renderQaGate={({ key, ...props }) => <QaGate key={key} {...props} />}
          renderDelivery={({ key, ...props }) => <Delivery key={key} {...props} />} />
      )}>
      {!analysis && !correction && <>
        {followUp && <section>
          <small>검토 중인 버전 {followUp.version}</small>
          <Markdown>{followUp.question}</Markdown>
        </section>}
        <div className="conversation-log">
        <section ref={chatLog} onScroll={trackScroll} tabIndex={0} aria-label="인터뷰 대화" aria-busy={!!pending}>
          {!history?.turns.length && <p className="muted">만들고 싶은 앱을 알려주세요.</p>}
          {history?.turns.map(turn => <article key={turn.request_id}>
            <div className="message user"><strong>나</strong><Markdown>{turn.content}</Markdown></div>
            <div className="message assistant"><strong>요구사항 분석 에이전트</strong>
              {turn.status === 'completed' ? <Markdown>{turn.answer}</Markdown> : turn.status === 'pending'
                ? <p role="status">답변을 작성하고 있습니다.</p>
                : <><p className="failure">{errors[turn.error] ?? '응답 작성에 실패했습니다.'}</p>
                  <button type="button" disabled={sending || pending || documentBusy} onClick={() => followUp ? answerInput.current?.focus() : setDraft(turn.content)}>질문 다시 입력</button></>}
            </div>
          </article>)}
          {sending && !pending && outbox.current && <article>
            <div className="message user"><strong>나</strong><Markdown>{outbox.current.content}</Markdown></div>
            <div className="message assistant"><strong>요구사항 분석 에이전트</strong><p role="status">답변을 작성하고 있습니다.</p></div>
          </article>}
        </section>
        {showLatest && <button type="button" className="latest-message" aria-label="새 답변 보기" onClick={scrollToLatest}>↓</button>}
        </div>
        {(error || loadError) && <p className="failure" role="alert">{error || loadError}</p>}
        {outbox.current && !sending && !pending && <p className="muted">전송한 질문의 저장 여부를 확인 중입니다. 기록에 없다면 같은 내용을 다시 전송할 수 있습니다.</p>}
        <form className="conversation-composer" onSubmit={submit}>
          <input id="answer" aria-label="메시지" ref={answerInput} value={followUp ? followUpAnswer : draft}
            onChange={event => followUp ? setFollowUpAnswer(event.target.value) : setDraft(event.target.value)}
            maxLength={followUp ? 2000 : 4000} disabled={sending || !!pending || documentBusy}
            placeholder="요구사항을 입력하세요" />
          <button disabled={!loaded || !(followUp ? followUpAnswer : draft).trim() || sending || !!pending || documentBusy}>
            {followUp ? '답하고 분석으로 돌아가기' : '보내기'}
          </button>
          {followUp && <button type="button" className="secondary" disabled={sending || pending || documentBusy}
            onClick={() => { setFollowUp(null); followUp.onCancel(); }}>취소</button>}
        </form>
      </>}
    </Requirements>
  </main>;
}

const showStatus = window.location.pathname === '/status'
  || (window.location.pathname === '/' && import.meta.env.VITE_HOME_PAGE === 'status');
const qaPath = window.location.pathname.replace(/\/$/, '');
const page = qaPath === '/qa-next' || qaPath === '/qa-next/reports'
  ? <QaConsole reports={qaPath.endsWith('/reports')} />
  : showStatus ? <Dashboard /> : <App />;
createRoot(document.getElementById('root')).render(page);
