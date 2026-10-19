import React, { useCallback, useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import './style.css';

const errors = {
  configuration: '모델 연결 설정을 확인해야 합니다.',
  unavailable: '모델 응답을 받지 못했습니다. 연결 상태를 확인한 뒤 다시 질문해 주세요.',
  interrupted: '서버 작업이 중단됐습니다. 입력 내용은 보관되어 있습니다.',
};

function readSaved(key, fallback) {
  try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch { return fallback; }
}
function save(key, value) {
  try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* Server records remain authoritative. */ }
}

function App() {
  const [history, setHistory] = useState(null);
  const [draft, setDraft] = useState(() => readSaved('interview-draft', ''));
  const [sending, setSending] = useState(false);
  const [error, setError] = useState('');
  const [loaded, setLoaded] = useState(false);
  const outbox = useRef(readSaved('interview-outbox', null));
  const version = useRef(0);
  const load = useCallback(async () => {
    const current = ++version.current;
    try {
      const response = await fetch('/api/interview', { cache: 'no-store', signal: AbortSignal.timeout(10000) });
      if (!response.ok) throw new Error('대화 기록을 불러오지 못했습니다. 잠시 후 다시 확인하세요.');
      const data = await response.json();
      if (current !== version.current) return;
      setHistory(data);
      setLoaded(true);
      setError('');
      const saved = outbox.current;
      if (saved && data.turns.some(turn => turn.request_id === saved.request_id)) {
        outbox.current = null;
        save('interview-outbox', null);
        setDraft(value => value.trim() === saved.content ? '' : value);
      }
    } catch (failure) {
      if (current === version.current) { setLoaded(false); setError(failure.message); }
    }
  }, []);
  useEffect(() => {
    load();
    const timer = setInterval(load, 2500);
    return () => { clearInterval(timer); ++version.current; };
  }, [load]);
  useEffect(() => { save('interview-draft', draft); }, [draft]);
  const pending = history?.turns.some(turn => turn.status === 'pending');
  async function submit(event) {
    event.preventDefault();
    if (!draft.trim() || sending || pending || !loaded) return;
    const content = draft.trim();
    const previous = outbox.current;
    const payload = previous?.content === content ? previous : { request_id: crypto.randomUUID(), content };
    outbox.current = payload;
    save('interview-outbox', payload);
    setSending(true);
    setError('');
    try {
      const response = await fetch('/api/interview/turns', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
        signal: AbortSignal.timeout(115000),
      });
      if (!response.ok) {
        const data = await response.json();
        throw new Error(typeof data.detail === 'string' ? data.detail : '입력 내용을 확인하세요. 최대 4,000자입니다.');
      }
      await load();
    } catch (failure) {
      setError(failure.name === 'TimeoutError' ? '응답 확인 시간이 초과됐습니다. 저장된 기록을 확인한 뒤 다시 전송해 주세요.' : failure.message);
    } finally { setSending(false); }
  }
  return <main>
    <header><p className="eyebrow">LOCAL DEVELOPMENT AGENT</p><h1>어떤 앱을 만들고 싶으세요?</h1>
      <p>목적과 사용자를 알려주세요. 필요한 내용을 하나씩 확인하겠습니다.</p></header>
    <div className="status" aria-live="polite">
      <span>{loaded ? '대화 저장소 연결됨' : '대화 저장소 확인 중'}</span>
      <span>{!history ? '문서 모델 설정 확인 중' : history.model === 'configured' ? '문서 모델 연결 설정됨' : '문서 모델 연결 설정 필요'}</span>
    </div>
    <section aria-label="인터뷰 대화" aria-busy={!!pending}>
      <h2>{history?.project?.title ?? '첫 프로젝트'} · 요구사항 인터뷰</h2>
      {!history?.turns.length && <p className="muted">예: 팀원들이 함께 사용할 업무 관리 앱을 만들고 싶어요.</p>}
      {history?.turns.map(turn => <article key={turn.request_id}>
        <div className="message user"><strong>나</strong><p>{turn.content}</p></div>
        <div className="message assistant"><strong>인터뷰 담당자</strong>
          {turn.status === 'completed' ? <p>{turn.answer}</p> : turn.status === 'pending'
            ? <p role="status">답변을 작성하고 있습니다. 새로고침해도 저장된 질문을 다시 확인할 수 있습니다.</p>
            : <><p className="failure">{errors[turn.error] ?? '응답 작성에 실패했습니다.'}</p>
              <button type="button" disabled={sending || pending} onClick={() => setDraft(turn.content)}>질문 다시 입력</button></>}
        </div>
      </article>)}
    </section>
    {error && <p className="failure" role="alert">{error}</p>}
    {outbox.current && !sending && !pending && <p className="muted">전송한 질문의 저장 여부를 확인 중입니다. 기록에 없다면 같은 내용을 다시 전송할 수 있습니다.</p>}
    <form onSubmit={submit}>
      <label htmlFor="answer">전달할 내용</label>
      <textarea id="answer" value={draft} onChange={event => setDraft(event.target.value)} maxLength={4000}
        rows={4} disabled={sending || !!pending} placeholder="만들고 싶은 앱이나 질문에 대한 답을 입력하세요." />
      <div className="form-footer"><small>{draft.length.toLocaleString()} / 4,000자</small>
        <button disabled={!loaded || !draft.trim() || sending || !!pending}>{sending || pending ? '답변 기다리는 중…' : '전송'}</button></div>
    </form>
    <p className="muted">답변은 보유 장비의 문서 모델이 작성합니다. 현재 단계는 요구사항을 확인하는 인터뷰이며, 문서 승인과 앱 구현은 후속 단계입니다.</p>
  </main>;
}

createRoot(document.getElementById('root')).render(<App />);
