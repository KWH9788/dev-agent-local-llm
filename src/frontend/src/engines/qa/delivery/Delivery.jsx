import React, { useCallback, useEffect, useRef, useState } from 'react';
import { api, jsonRequest } from '../../../platform/shared/api.js';
import PreviewPanel from './PreviewPanel.jsx';
import DeliveryReview from './DeliveryReview.jsx';
import { newRequestId } from '../../../platform/shared/request-id.js';

export default function Delivery({ projectId, generation, available, disabled, onPreview, onFixed, onInspection, workspace, launchLabel = '미리보기 열기' }) {
  const deliveryPath = id => `/api/projects/${projectId}/generations/${id}/delivery`;
  const base = deliveryPath(generation.id);
  const [state, setState] = useState(null);
  const [error, setError] = useState('');
  const [loadError, setLoadError] = useState('');
  const [busy, setBusy] = useState(false);
  const [panelOpen, setPanelOpen] = useState(false);
  const [panelView, setPanelView] = useState('checks');
  const reviewDialog = useRef(null);
  const loadVersion = useRef(0);
  const acting = useRef(false);
  const openReview = () => reviewDialog.current.showModal();
  const load = useCallback(async () => {
    const version = ++loadVersion.current;
    try {
      const next = await api(base);
      if (version === loadVersion.current) { setState(next); setLoadError(''); }
      return true;
    } catch (failure) {
      if (version === loadVersion.current) setLoadError(failure.message);
    }
  }, [base]);
  useEffect(() => { load(); const timer = setInterval(load, 2500); return () => clearInterval(timer); }, [load]);
  const preview = state?.previews.find(row => ['queued', 'starting', 'ready'].includes(row.status));
  const browserStorage = generation.implementation?.storage === 'localStorage';
  async function act(operation) {
    if (acting.current) return false;
    acting.current = true;
    setBusy(true); setError('');
    try { await operation(); return true; }
    catch (failure) { setError(failure.message); return false; }
    finally { await load(); acting.current = false; setBusy(false); }
  }
  const post = (path, body) => api(path, jsonRequest('POST', body));
  const start = (id = generation.id) => post(deliveryPath(id) + '/previews', { request_id: newRequestId() });
  const stop = () => post(base + `/previews/${preview.id}/stop`, {});
  const actionable = !!state && !loadError && available && !disabled && !busy;
  function url() {
    if (preview.hostname) return `http://${preview.hostname}:${preview.port}/`;
    const value = new URL(window.location.href);
    value.port = String(preview.port); value.pathname = '/'; value.search = ''; value.hash = '';
    return value.href;
  }
  const canEmbed = preview?.status === 'ready' && window.location.origin === import.meta.env.VITE_PREVIEW_FRAME_ANCESTOR
    && new URL(url()).origin !== window.location.origin;
  return <section className={workspace ? 'preview-workspace' : 'preview-actions'} id={`delivery-${generation.id}`} aria-label="직접 확인과 결과물">
    {onPreview && <div className="preview-launch">
      <button type="button" disabled={!actionable} onClick={async () => {
        if (preview || await act(() => start())) onPreview();
      }}>{busy ? '미리보기 요청 중…' : launchLabel}</button>
      {(error || loadError) && <p role="alert" className="failure">{error || loadError}</p>}
    </div>}
    {workspace && <>
      <div className="preview-title"><h1>미리보기</h1>
        {!panelOpen && <button type="button" className="secondary" onClick={openReview}>납품 검토</button>}
      </div>
      {canEmbed && <iframe className="app-preview-frame" title="생성된 웹앱" src={url()}
        sandbox={browserStorage ? 'allow-scripts allow-forms allow-same-origin' : 'allow-scripts allow-forms'} />}
      {!canEmbed && <p>{preview?.status === 'ready'
        ? <a href={url()} target="_blank" rel="noopener noreferrer">미리보기 열기</a>
        : preview ? '미리보기 준비 중…' : '실행 중인 미리보기가 없습니다.'}</p>}
      {!panelOpen && (error || loadError) && <p role="alert" className="failure">{error || loadError}</p>}
      <PreviewPanel state={state} preview={preview} base={base} disabled={!actionable}
        generationId={generation.id}
        open={panelOpen} onToggle={setPanelOpen} view={panelView} onView={setPanelView}
        onReview={openReview} onSaved={load} error={error || loadError} busy={busy}
        onChangeRunning={() => act(preview ? stop : () => start())}
        onFeedback={body => act(() => post(base + '/feedback', body))}
        onFixed={async id => {
          if (await act(async () => { if (preview) await stop(); await start(id); })) onFixed(id);
        }} />
      <DeliveryReview dialog={reviewDialog} state={state} preview={preview} generation={generation}
        base={base} disabled={!actionable} onSaved={load}
        onChecks={() => { reviewDialog.current.close(); setPanelView('checks'); setPanelOpen(true); }}
        onInspection={() => { reviewDialog.current.close(); onInspection(); }} />
    </>}
  </section>;
}
