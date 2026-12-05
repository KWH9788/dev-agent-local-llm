import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { api, jsonRequest } from '../../shared/api.js';
import Markdown from '../../shared/Markdown.jsx';

const moves = { ArrowLeft: [-16, 0], ArrowRight: [16, 0], ArrowUp: [0, -16], ArrowDown: [0, 16] };

export default function PreviewPanel({ state, preview, base, disabled, onSaved }) {
  const [open, setOpen] = useState(false);
  const [width, setWidth] = useState(360);
  const panel = useRef(null);
  const handle = useRef(null);
  const position = useRef(null);
  const gesture = useRef(null);
  const restoreFocus = useRef(false);

  function place(left, top) {
    const box = panel.current;
    const x = Math.max(0, Math.min(left, document.documentElement.clientWidth - box.offsetWidth));
    const y = Math.max(0, Math.min(top, window.innerHeight - box.offsetHeight));
    Object.assign(box.style, { left: `${x}px`, top: `${y}px`, right: 'auto' });
    position.current = [x, y];
  }
  useLayoutEffect(() => {
    if (position.current) place(...position.current);
    if (restoreFocus.current) {
      handle.current?.focus({ preventScroll: true });
      restoreFocus.current = false;
    }
  }, [open, width]);
  useEffect(() => {
    const resize = () => { if (position.current) place(...position.current); };
    window.addEventListener('resize', resize);
    return () => window.removeEventListener('resize', resize);
  }, []);
  function toggle(next) {
    const { left, top } = panel.current.getBoundingClientRect();
    position.current = [left, top];
    restoreFocus.current = true;
    setOpen(next);
  }
  function start(event) {
    if (!event.isPrimary || event.button !== 0) return;
    const { left, top } = panel.current.getBoundingClientRect();
    gesture.current = { id: event.pointerId, x: event.clientX, y: event.clientY, left, top, moved: false };
    event.currentTarget.setPointerCapture(event.pointerId);
  }
  function move(event) {
    const drag = gesture.current;
    if (!drag || drag.id !== event.pointerId || !event.currentTarget.hasPointerCapture(event.pointerId)) return;
    const dx = event.clientX - drag.x;
    const dy = event.clientY - drag.y;
    if (!drag.moved && Math.hypot(dx, dy) < 5) return;
    drag.moved = true;
    place(drag.left + dx, drag.top + dy);
  }
  function keyMove(event) {
    const offset = moves[event.key];
    if (!offset) return;
    event.preventDefault();
    const { left, top } = panel.current.getBoundingClientRect();
    place(left + offset[0], top + offset[1]);
  }
  const movement = { onPointerDown: start, onPointerMove: move, onKeyDown: keyMove };
  const saved = new Map(state.observations.map(item => [item.scenario_id, item]));
  return <aside ref={panel} className="preview-panel" aria-label="확인 항목" style={{ '--panel-width': `${width}px` }}>
    {open ? <>
      <div className="preview-panel-header">
        <button ref={handle} className="secondary preview-handle" aria-label="확인 패널 이동, 방향키 사용 가능" {...movement}>⠿ 확인 항목</button>
        <button className="secondary" onClick={() => toggle(false)}>접기</button>
      </div>
      <label>패널 폭<input type="range" min="240" max="560" value={width} onChange={event => setWidth(Number(event.target.value))} /></label>
      {!Object.keys(state.scenarios).length && <p>이 생성본에서 확인할 승인 시나리오가 없습니다.</p>}
      {Object.entries(state.scenarios).map(([id, scenario]) => <ScenarioObservation key={id}
        id={id} scenario={scenario} saved={saved.get(id)} preview={preview} base={base}
        disabled={disabled || !preview.requests} onSaved={onSaved} />)}
    </> : <button ref={handle} className="secondary preview-handle" aria-expanded={false} {...movement}
      onClick={event => { if (!event.detail || !gesture.current?.moved) toggle(true); }}>확인 항목 ▸</button>}
  </aside>;
}

const results = { unchecked: '미확인', passed: '예상대로 동작함', failed: '문제 있음' };

function ScenarioObservation({ id, scenario, saved, preview, base, disabled, onSaved }) {
  const [edit, setEdit] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const value = edit ?? { result: saved?.result ?? 'unchecked', note: saved?.note ?? '' };

  async function submit(event) {
    event.preventDefault();
    if (disabled || busy) return;
    setBusy(true);
    setError('');
    try {
      await api(`${base}/observations/${encodeURIComponent(id)}`, jsonRequest('PUT', { ...value, preview_id: preview.id }));
      await onSaved();
      setEdit(null);
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  }
  return <form className="scenario-observation" onSubmit={submit}>
    <strong>{id}</strong>
    <ol>{scenario.steps.map((step, index) => <li key={index}><Markdown>{step}</Markdown></li>)}</ol>
    <strong>기대 결과</strong><Markdown>{scenario.expected}</Markdown>
    <label>직접 확인 결과<select value={value.result} disabled={disabled || busy} onChange={event => setEdit({ ...value, result: event.target.value })}>
      {Object.entries(results).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
    </select></label>
    {value.result !== 'unchecked' && <label>메모 (선택)<textarea rows={2} maxLength={2000} value={value.note} disabled={disabled || busy}
      onChange={event => setEdit({ ...value, note: event.target.value })} /></label>}
    <button disabled={disabled || busy || !edit}>확인 결과 저장</button>
    {saved && !edit && <p role="status">저장됨 · {results[saved.result]}</p>}
    {error && <p className="failure" role="alert">{error}</p>}
  </form>;
}
