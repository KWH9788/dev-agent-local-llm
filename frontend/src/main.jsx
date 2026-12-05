import React, { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { newRequestId } from './shared/request-id.js';
import Dashboard from './features/dashboard/Dashboard.jsx';
import Requirements from './features/requirements/Requirements.jsx';
import Markdown from './shared/Markdown.jsx';
import ModelRuntime from './features/models/ModelRuntime.jsx';
import { api, elapsedSeconds, jsonRequest, readSaved, save, removeSaved, removeProjectEdits } from './shared/api.js';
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
  const [creating, setCreating] = useState(false);
  const [deleting, setDeleting] = useState(null);
  const [confirmation, setConfirmation] = useState('');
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
      setTitle(''); setSelected(project); setDeleting(null);
    } catch (failure) { setError(failure.message); }
    finally { setBusy(false); }
  }
  async function deleteProject(event) {
    event.preventDefault();
    if (busy || confirmation !== deleting.title) return;
    setBusy(true); setError('');
    try {
      await api(`/api/projects/${deleting.id}`, jsonRequest('DELETE', { title: confirmation }));
      ++listVersion.current;
      removeSaved(`interview-${deleting.id}-draft`);
      removeSaved(`interview-${deleting.id}-outbox`);
      removeSaved(`requirements-${deleting.id}-outbox`);
      removeProjectEdits(deleting.id);
      if (deleting.id === 1) { removeSaved('interview-draft'); removeSaved('interview-outbox'); }
      setProjects(items => items.filter(item => item.id !== deleting.id));
      setDeleting(null); setConfirmation('');
    } catch (failure) { setError(failure.message); }
    finally { setBusy(false); }
  }
  if (selected) return <Chat key={selected.id} projectId={selected.id} onBack={() => { setSelected(null); setError(''); }} />;
  return <main className="research-workspace">
    <header className="workspace-header"><h1>작업할 채팅</h1><a href="/status">서비스 상황판</a><button type="button" onClick={() => { setCreating(true); setDeleting(null); }}>새 채팅</button></header>
    {listError && <p className="failure" role="alert">{listError}</p>}
    {creating && <section aria-label="새 프로젝트">
      <h2>새 프로젝트에서 시작</h2>
      <form onSubmit={create}>
        <label htmlFor="project-title">프로젝트 이름</label>
        <input id="project-title" value={title} onChange={event => setTitle(event.target.value)} maxLength={100} autoFocus required disabled={busy} placeholder="예: 팀 업무 관리 앱" />
        <div className="actions"><button disabled={busy || !title.trim()}>{busy ? '처리 중…' : '새 프로젝트 만들고 채팅 열기'}</button>
          <button type="button" className="secondary" disabled={busy} onClick={() => { setCreating(false); setError(''); }}>취소</button></div>
      </form>
    </section>}
    <section aria-label="기존 프로젝트">
      <h2>기존 프로젝트</h2>
      {projects === null ? <p role="status">프로젝트를 확인하고 있습니다.</p>
        : !projects.length ? <p className="muted">저장된 프로젝트가 없습니다. ‘새 채팅’에서 시작하세요.</p>
          : projects.map(project => <article className="project-card" key={project.id} aria-label={project.title}>
            <h3>{project.title}</h3>
            <p className="muted">질문 {project.turn_count}개 · 최근 활동 {new Date(project.updated_at).toLocaleString()}</p>
            <div className="actions"><button disabled={busy} onClick={() => { setDeleting(null); setError(''); setSelected(project); }}>이어서 채팅</button>
              <button className="secondary danger" disabled={busy} onClick={() => { setDeleting(project); setConfirmation(''); setError(''); }}>프로젝트 삭제</button></div>
          </article>)}
    </section>
    {deleting && <section className="delete-confirmation" aria-label="프로젝트 삭제 확인">
      <h2>“{deleting.title}” 프로젝트를 삭제할까요?</h2>
      <p>이 프로젝트와 모든 대화·요구사항 초안이 영구 삭제되며 복구할 수 없습니다. 다른 프로젝트는 유지됩니다.</p>
      <form onSubmit={deleteProject}>
        <label htmlFor="delete-title">삭제할 프로젝트 이름을 그대로 입력하세요</label>
        <input id="delete-title" value={confirmation} onChange={event => setConfirmation(event.target.value)} disabled={busy} autoComplete="off" autoFocus />
        <div className="actions"><button className="danger" disabled={busy || confirmation !== deleting.title}>프로젝트와 기록 영구 삭제</button>
          <button className="secondary" type="button" disabled={busy} onClick={() => setDeleting(null)}>삭제 취소</button></div>
      </form>
    </section>}
    {error && <p className="failure" role="alert">{error}</p>}

  </main>;
}

function Chat({ projectId, onBack }) {
  const draftKey = `interview-${projectId}-draft`;
  const outboxKey = `interview-${projectId}-outbox`;
  const [history, setHistory] = useState(null);
  const [stage, setStage] = useState(1);
  const [availableStage, setAvailableStage] = useState(1);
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
  const focusAnswer = useRef(false);
  useEffect(() => {
    if (!analysis && focusAnswer.current) {
      answerInput.current?.focus();
      focusAnswer.current = false;
    }
  }, [analysis]);
  function followUp(question) {
    setDraft(value => value || `질문: ${question.slice(0, 3800)}\n답변: `);
    focusAnswer.current = true;
    navigate(1);
  }
  async function submit(event) {
    event.preventDefault();
    if (!draft.trim() || sending || pending || documentBusy || !loaded) return;
    const content = draft.trim();
    const previous = outbox.current;
    const payload = previous?.content === content ? previous : { request_id: newRequestId(), content };
    outbox.current = payload; save(outboxKey, payload);
    setSending(true); setError('');
    try {
      await api(`/api/projects/${projectId}/interview/turns`, {
        ...jsonRequest('POST', payload), signal: AbortSignal.timeout(750000),
      });
      await load();
    } catch (failure) {
      if (active.current) setError(failure.name === 'TimeoutError' ? '응답 확인 시간이 초과됐습니다. 저장된 기록을 확인한 뒤 다시 전송해 주세요.' : failure.message);
    } finally { if (active.current) setSending(false); }
  }
  return <main className={`research-workspace ${stage === 1 ? 'conversation-screen' : ''}`}>
    <header className="workspace-header">
      <button className="secondary" onClick={onBack}>채팅 목록</button>
      <strong>{history?.project?.title ?? '프로젝트 불러오는 중'}</strong>
      <nav aria-label="프로젝트 단계">
        {['대화', '요구사항 분석', '생성·검사', '미리보기'].map((name, index) =>
          <button type="button" key={name} className="secondary" disabled={index + 1 > availableStage || !!correction}
            aria-current={stage === index + 1 ? 'step' : undefined} onClick={() => navigate(index + 1)}>{name}</button>)}
      </nav>
    </header>
    {!analysis && !correction && <>
      <h1>요구사항 대화</h1>
      {(sending || pending) && <ModelRuntime />}
      <div className="conversation-log">
      <section ref={chatLog} onScroll={trackScroll} tabIndex={0} aria-label="인터뷰 대화" aria-busy={!!pending}>
        {!history?.turns.length && <p className="muted">만들고 싶은 앱을 알려주세요.</p>}
        {history?.turns.map(turn => <article key={turn.request_id}>
          <div className="message user"><strong>나</strong><Markdown>{turn.content}</Markdown></div>
          <div className="message assistant"><strong>요구사항 분석 에이전트</strong>
            {turn.status === 'completed' ? <Markdown>{turn.answer}</Markdown> : turn.status === 'pending'
              ? <p role="status">답변을 작성하고 있습니다. 새로고침해도 저장된 질문을 다시 확인할 수 있습니다.</p>
              : <><p className="failure">{errors[turn.error] ?? '응답 작성에 실패했습니다.'}</p>
                <button type="button" disabled={sending || pending || documentBusy} onClick={() => setDraft(turn.content)}>질문 다시 입력</button></>}
            {turn.finished_at && <small className="muted">처리 시간 {elapsedSeconds(turn)}초</small>}
          </div>
        </article>)}
      </section>
      {showLatest && <button type="button" className="latest-message" aria-label="새 답변 보기" onClick={scrollToLatest}>↓</button>}
      </div>
      {(error || loadError) && <p className="failure" role="alert">{error || loadError}</p>}
      {outbox.current && !sending && !pending && <p className="muted">전송한 질문의 저장 여부를 확인 중입니다. 기록에 없다면 같은 내용을 다시 전송할 수 있습니다.</p>}
      <form className="conversation-composer" onSubmit={submit}>
        <label htmlFor="answer">전달할 내용</label>
        <textarea id="answer" ref={answerInput} value={draft} onChange={event => setDraft(event.target.value)} maxLength={4000}
          rows={2} disabled={sending || !!pending || documentBusy} placeholder="만들고 싶은 앱이나 질문에 대한 답을 입력하세요." />
        <div className="form-footer"><small>{draft.length.toLocaleString()} / 4,000자</small>
          <button disabled={!loaded || !draft.trim() || sending || !!pending || documentBusy}>{sending || pending ? '답변 기다리는 중…' : '전송'}</button></div>
      </form>
    </>}
    <Requirements projectId={projectId} stage={stage} correction={correction} setCorrection={setCorrection}
      disabled={!loaded || sending || !!pending} onBusy={setDocumentBusy} onFollowUp={followUp}
      onNavigate={navigate} onAvailability={setAvailableStage}
      latestSequence={history?.turns.filter(turn => turn.status === 'completed').at(-1)?.sequence} />
  </main>;
}

const showStatus = window.location.pathname === '/status'
  || (window.location.pathname === '/' && import.meta.env.VITE_HOME_PAGE === 'status');
createRoot(document.getElementById('root')).render(showStatus ? <Dashboard /> : <App />);
