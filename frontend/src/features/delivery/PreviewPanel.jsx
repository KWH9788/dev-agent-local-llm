import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { api, jsonRequest } from '../../shared/api.js';
import Markdown from '../../shared/Markdown.jsx';

const moves = { ArrowLeft: [-16, 0], ArrowRight: [16, 0], ArrowUp: [0, -16], ArrowDown: [0, 16] };
const results = { unchecked: '미확인', passed: '예상대로 동작함', failed: '문제 있음' };
const inset = 8;

function fitSize(width, height) {
  return {
    width: Math.min(document.documentElement.clientWidth - 2 * inset, Math.max(240, width)),
    height: Math.min(window.innerHeight - 2 * inset, Math.max(220, height)),
  };
}

export default function PreviewPanel({ state, preview, base, disabled, busy, onSaved, onApprove, management, error, children }) {
  const [open, setOpen] = useState(false);
  const [view, setView] = useState('scenario');
  const [index, setIndex] = useState(0);
  const [size, setSize] = useState({ width: 360, height: 560 });
  const [drafts, setDrafts] = useState({});
  const panel = useRef(null);
  const handle = useRef(null);
  const position = useRef(null);
  const drag = useRef(null);
  const restoreFocus = useRef(false);
  const saved = new Map((state?.observations ?? []).map(item => [item.scenario_id, item]));
  const scenarios = Object.entries(state?.scenarios ?? {});
  const canRecord = preview?.status === 'ready' && !!preview.requests;

  function place(left, top) {
    const box = panel.current;
    const x = Math.max(inset, Math.min(left, document.documentElement.clientWidth - box.offsetWidth - inset));
    const y = Math.max(inset, Math.min(top, window.innerHeight - box.offsetHeight - inset));
    Object.assign(box.style, { left: `${x}px`, top: `${y}px`, right: 'auto' });
    position.current = [x, y];
  }
  useLayoutEffect(() => {
    if (position.current) place(...position.current);
    if (restoreFocus.current) {
      handle.current?.focus({ preventScroll: true });
      restoreFocus.current = false;
    }
  }, [open, size]);
  useEffect(() => {
    const resize = () => { if (position.current) place(...position.current); };
    window.addEventListener('resize', resize);
    return () => window.removeEventListener('resize', resize);
  }, []);
  useEffect(() => { setDrafts({}); }, [preview?.id]);

  function toggle(next) {
    const { left, top } = panel.current.getBoundingClientRect();
    position.current = [left, top];
    restoreFocus.current = true;
    setOpen(next);
  }
  function start(event) {
    if (!event.isPrimary || event.button !== 0) return;
    drag.current = { id: event.pointerId, x: event.clientX, y: event.clientY,
      bounds: panel.current.getBoundingClientRect(), moved: false };
    event.currentTarget.setPointerCapture(event.pointerId);
  }
  function pointerDelta(event) {
    const current = drag.current;
    if (!current || current.id !== event.pointerId || !event.currentTarget.hasPointerCapture(event.pointerId)) return null;
    const dx = event.clientX - current.x;
    const dy = event.clientY - current.y;
    if (!current.moved && Math.hypot(dx, dy) < 5) return null;
    current.moved = true;
    return [dx, dy];
  }
  function move(event) {
    const delta = pointerDelta(event);
    if (!delta) return;
    place(drag.current.bounds.left + delta[0], drag.current.bounds.top + delta[1]);
  }
  function resize(bounds, dx, dy, corner) {
    const side = corner === 'left' ? -1 : 1;
    const next = fitSize(bounds.width + dx * side, bounds.height + dy);
    position.current = [side === -1 ? bounds.right - next.width : bounds.left, bounds.top];
    setSize(next);
  }
  function keyMove(event) {
    const offset = moves[event.key];
    if (!offset) return;
    event.preventDefault();
    const { left, top } = panel.current.getBoundingClientRect();
    place(left + offset[0], top + offset[1]);
  }
  function updateDraft(id, value) {
    setDrafts(previous => {
      const next = { ...previous };
      if (value) next[id] = value;
      else delete next[id];
      return next;
    });
  }
  const movement = { onPointerDown: start, onPointerMove: move, onKeyDown: keyMove };

  return <aside ref={panel} className="preview-panel" aria-label="확인 항목"
    style={{ '--panel-width': `${size.width}px`, '--panel-height': `${size.height}px` }}>
    {open && <div className="preview-panel-header">
        <button ref={handle} className="secondary preview-handle" aria-label="확인 패널 이동, 방향키 사용 가능" {...movement}>⠿ 확인 항목</button>
        {view === 'scenario' && <button onClick={() => setView('management')}>관리</button>}
        <button className="secondary" onClick={() => toggle(false)}>접기</button>
      </div>}
      <div className="preview-panel-content" hidden={!open}>
        {error && <p role="alert">{error}</p>}
        {view !== 'scenario' && <button onClick={() => setView('scenario')}>확인 항목으로 돌아가기</button>}
        {view === 'management' && management}
        {view === 'scenario' && <>
          {scenarios.length === 0 && <p>확인할 항목이 없습니다.</p>}
          {scenarios.slice(index, index + 1).map(([id, scenario]) => <React.Fragment key={id}>
            <h3>확인 항목 {index + 1} / {scenarios.length}</h3>
            <ScenarioObservation id={id} scenario={scenario} saved={saved.get(id)} edit={drafts[id]} preview={preview} base={base}
              disabled={disabled || !canRecord} onEdit={value => updateDraft(id, value)} onSaved={onSaved} />
            {index > 0 && <button onClick={() => setIndex(index - 1)}>이전 항목</button>}
            {index + 1 < scenarios.length && <button onClick={() => setIndex(index + 1)}>{saved.get(id) ? '다음 항목' : '건너뛰기'}</button>}
          </React.Fragment>)}
          <button onClick={() => setView('results')}>확인 결과 보기</button>
        </>}
        {view === 'results' && <>
          <h3>확인 결과</h3>
          {scenarios.map(([id, scenario], i) => <article key={id}>
            <button onClick={() => { setIndex(i); setView('scenario'); }}>확인 항목 {i + 1} · {results[saved.get(id)?.result ?? 'unchecked']}</button>
            <Markdown>{scenario.expected}</Markdown>
            {saved.get(id)?.note && <p>{saved.get(id).note}</p>}
          </article>)}
          {children}
          <FinalApproval state={state} saved={saved} scenarios={scenarios} base={base} onApprove={onApprove}
            disabled={disabled || busy || !canRecord || Object.keys(drafts).length > 0} />
        </>}
      </div>
      {open && <div className="preview-panel-corners">
        {['left', 'right'].map(corner => <button key={corner} type="button" className={`secondary resize-corner resize-corner-${corner}`}
          aria-label={`${corner === 'left' ? '왼쪽' : '오른쪽'} 모서리에서 패널 크기 조절, 방향키 사용 가능`}
          onPointerDown={start} onPointerMove={event => {
            const delta = pointerDelta(event);
            if (delta) resize(drag.current.bounds, ...delta, corner);
          }} onKeyDown={event => {
            const offset = moves[event.key];
            if (!offset) return;
            event.preventDefault();
            resize(panel.current.getBoundingClientRect(), ...offset, corner);
          }} />)}
      </div>}
    {!open && <button ref={handle} className="secondary preview-handle" aria-expanded={false} {...movement}
      onClick={event => { if (!event.detail || !drag.current?.moved) toggle(true); }}>확인 항목 ▸</button>}
  </aside>;
}

function ScenarioObservation({ id, scenario, saved, edit, preview, base, disabled, onEdit, onSaved }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const value = edit ?? { result: saved?.result ?? 'unchecked', note: saved?.note ?? '' };

  async function submit(observation) {
    if (disabled || busy) return;
    setBusy(true);
    setError('');
    try {
      await api(`${base}/observations/${encodeURIComponent(id)}`, jsonRequest('PUT', { ...observation, preview_id: preview.id }));
      if (await onSaved()) onEdit(null);
      else setError('저장한 결과를 불러오지 못했습니다. 다시 확인해 주세요.');
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  }
  return <form className="scenario-observation" onSubmit={event => { event.preventDefault(); submit(value); }}>
    <ol>{scenario.steps.map((step, index) => <li key={index}><Markdown>{step}</Markdown></li>)}</ol>
    <strong>기대 결과</strong><Markdown>{scenario.expected}</Markdown>
    {['passed', 'failed'].map(result => <button key={result} type="button" aria-pressed={saved?.result === result}
      disabled={disabled || busy} onClick={() => submit({ ...value, result })}>{results[result]}</button>)}
    {value.result !== 'unchecked' && <label>메모 (최종 승인에 필요)<textarea rows={2} maxLength={2000} value={value.note} disabled={disabled || busy}
      onChange={event => onEdit({ ...value, note: event.target.value })} /></label>}
    {edit && <button disabled={disabled || busy}>메모 저장</button>}
    {saved && !edit && <p role="status">저장됨 · {results[saved.result]}</p>}
    {error && <p className="failure" role="alert">{error}</p>}
  </form>;
}

function FinalApproval({ state, saved, scenarios, base, disabled, onApprove }) {
  const [confirmed, setConfirmed] = useState(false);
  const observations = scenarios.map(([id]) => ({
    scenario_id: id, passed: saved.get(id)?.result === 'passed', note: saved.get(id)?.note ?? '',
  }));
  const evidence = JSON.stringify(observations);
  useEffect(() => { setConfirmed(false); }, [evidence, state?.verification_id, disabled]);
  if (!state) return null;
  const allRecorded = observations.length > 0 && observations.every(row => row.passed && row.note.trim());
  const ready = !!state.verification_id && !state.blockers.length && allRecorded;
  return <section className="preview-approval" aria-label="최종 승인">
    <h3>최종 승인</h3>
    {state.blockers.map(message => <p className="failure" key={message}>{message}</p>)}
    {state.blockers.length > 0 && <a href={base.replace(/\/delivery$/, '/verifications')} target="_blank" rel="noopener noreferrer">검사 기록 보기</a>}
    {state.approved ? <p>이 코드·검사 버전의 최종 승인이 기록됐습니다.</p> : <>
      {observations.length > 0 && !allRecorded
        && <p className="muted">모든 확인 항목에 ‘예상대로 동작함’과 메모를 저장하면 승인할 수 있습니다.</p>}
      <label className="check-label"><input type="checkbox" checked={confirmed} disabled={disabled || !ready}
        onChange={event => setConfirmed(event.target.checked)} />현재 코드와 모든 시나리오를 직접 확인하고 최종 승인합니다</label>
      <button type="button" disabled={disabled || !ready || !confirmed} onClick={() => onApprove(observations)}>최종 승인</button>
    </>}
    {state.can_download && <a href={base + '/bundle'}>앱·실행 안내·검사 결과 ZIP 다운로드</a>}
  </section>;
}
