import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { api, jsonRequest } from '../../../platform/shared/api.js';
import PreviewResults from './PreviewResults.jsx';

const moves = { ArrowLeft: [-16, 0], ArrowRight: [16, 0], ArrowUp: [0, -16], ArrowDown: [0, 16] };
const results = { unchecked: '미확인', passed: '예상대로 동작함', failed: '문제 있음' };
const inset = 8;

function fitSize(width, height) {
  return {
    width: Math.min(document.documentElement.clientWidth - 2 * inset, Math.max(240, width)),
    height: Math.min(window.innerHeight - 2 * inset, Math.max(220, height)),
  };
}

export default function PreviewPanel({ state, preview, base, disabled, open, onToggle, onReview, onSaved,
  view = 'checks', onView, generationId, error, busy, onChangeRunning, onFeedback, onFixed }) {
  const [size, setSize] = useState({ width: 350, height: 560 });
  const [saving, setSaving] = useState(false);
  const panel = useRef(null);
  const handle = useRef(null);
  const position = useRef(null);
  const drag = useRef(null);
  const previousOpen = useRef(open);
  const saved = new Map((state?.observations ?? [])
    .filter(item => item.preview_id === preview?.id)
    .map(item => [item.scenario_id, item]));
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
    if (previousOpen.current !== open) {
      handle.current?.focus({ preventScroll: true });
      previousOpen.current = open;
    }
  }, [open, size]);
  useEffect(() => {
    const resize = () => { if (position.current) place(...position.current); };
    window.addEventListener('resize', resize);
    return () => window.removeEventListener('resize', resize);
  }, []);

  function toggle(next) {
    const { left, top } = panel.current.getBoundingClientRect();
    position.current = [left, top];
    onToggle(next);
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
  const movement = { onPointerDown: start, onPointerMove: move, onKeyDown: keyMove };

  return <aside ref={panel} className="preview-panel" aria-label="확인 항목"
    style={{ '--panel-width': `${size.width}px`, '--panel-height': `${size.height}px` }}>
    {open && <div className="preview-panel-header">
        <button ref={handle} className="secondary preview-handle" aria-label="확인 패널 이동, 방향키 사용 가능" {...movement}>⠿ 확인 항목</button>
        <button className="secondary" aria-label="확인 항목 접기" onClick={() => toggle(false)}>접기</button>
      </div>}
      {open && <div className="preview-panel-menu" role="group" aria-label="미리보기 패널 메뉴">
        {Object.entries({ checks: '확인 항목', manage: '관리', results: '결과' }).map(([id, label]) =>
          <button key={id} type="button" className={view === id ? undefined : 'secondary'}
            aria-pressed={view === id} onClick={() => onView(id)}>{label}</button>)}
      </div>}
      <div className="preview-panel-content" hidden={!open}>
        {error && <p className="failure" role="alert">{error}</p>}
        <div hidden={view !== 'checks'}>
        {scenarios.length === 0 && <p>확인할 항목이 없습니다.</p>}
        {scenarios.map(([id, scenario]) => <ScenarioObservation key={id} id={id}
          scenario={scenario} saved={saved.get(id)} preview={preview} base={base}
          disabled={disabled || !canRecord || saving} onSaved={onSaved} onSaving={setSaving} />)}
        </div>
        {view === 'manage' && <>
          <p role="status">생성본 {generationId.slice(0, 8)} · {preview
            ? (preview.status === 'ready' ? '실행 중' : '준비 중') : '종료됨'}</p>
          <button type="button" disabled={disabled || saving} onClick={onChangeRunning}>
            {busy ? '미리보기 요청 중…' : preview ? '미리보기 종료' : '미리보기 다시 시작'}
          </button>
          {!preview && <p className="muted">새 세션이 시작되면 확인 항목을 다시 기록할 수 있습니다.</p>}
        </>}
        <div hidden={view !== 'results'}>
          <PreviewResults scenarios={scenarios} saved={saved} labels={results} preview={preview}
            feedback={state?.feedback ?? []} disabled={disabled || saving} generationId={generationId}
            onFeedback={onFeedback} onFixed={onFixed} />
        </div>
      </div>
      {open && <button type="button" className="secondary preview-review-action" disabled={saving}
        onClick={onReview}>납품 검토</button>}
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

function ScenarioObservation({ id, scenario, saved, preview, base, disabled, onSaved, onSaving }) {
  const [error, setError] = useState('');
  const result = saved?.result ?? 'unchecked';
  async function submit(nextResult, note) {
    onSaving(true);
    setError('');
    try {
      await api(`${base}/observations/${encodeURIComponent(id)}`, jsonRequest('PUT', {
        result: nextResult, note, preview_id: preview.id,
      }));
      if (!await onSaved()) setError('저장한 결과를 불러오지 못했습니다.');
    } catch (failure) {
      setError(failure.message);
    } finally {
      onSaving(false);
    }
  }
  return <article className="scenario-observation">
    <strong>{scenario.steps.join(' · ')}</strong>
    <p>{scenario.expected}</p>
    <label>직접 확인 결과 <select value={result} disabled={disabled}
      onChange={event => submit(event.target.value, saved?.note ?? '')}>
      {Object.entries(results).map(([value, label]) => <option value={value} key={value}>{label}</option>)}
    </select></label>
    {result === 'failed' && <label>메모 (선택)<textarea key={saved?.note} maxLength={2000}
      defaultValue={saved?.note ?? ''} disabled={disabled} onBlur={event => {
        if (event.target.value.trim() !== (saved?.note ?? '')) submit(result, event.target.value);
      }} /></label>}
    {error && <p className="failure" role="alert">{error}</p>}
  </article>;
}
