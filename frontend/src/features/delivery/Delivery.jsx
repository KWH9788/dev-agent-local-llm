import React, { useCallback, useEffect, useRef, useState } from 'react';
import { api, jsonRequest } from '../../shared/api.js';
import PreviewPanel from './PreviewPanel.jsx';
import DeliveryReview from './DeliveryReview.jsx';
import { newRequestId } from '../../shared/request-id.js';

export default function Delivery({ projectId, generation, available, disabled, onPreview, onInspection, workspace, launchLabel = '미리보기 열기' }) {
  const base = `/api/projects/${projectId}/generations/${generation.id}/delivery`;
  const [state, setState] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [panelOpen, setPanelOpen] = useState(false);
  const reviewDialog = useRef(null);
  const loadVersion = useRef(0);
  const openReview = () => reviewDialog.current.showModal();
  const load = useCallback(async () => {
    const version = ++loadVersion.current;
    try {
      const next = await api(base);
      if (version === loadVersion.current) { setState(next); setError(''); }
      return true;
    } catch (failure) {
      if (version === loadVersion.current) setError(failure.message);
    }
  }, [base]);
  useEffect(() => { load(); const timer = setInterval(load, 2500); return () => clearInterval(timer); }, [load]);
  const preview = state?.previews.find(row => ['queued', 'starting', 'ready'].includes(row.status));
  const browserStorage = generation.implementation?.storage === 'localStorage';
  async function act(path, body) {
    setBusy(true); setError('');
    try { await api(base + path, jsonRequest('POST', body)); await load(); return true; }
    catch (failure) { setError(failure.message); }
    finally { setBusy(false); }
  }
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
      <button type="button" disabled={!state || !available || disabled || busy} onClick={async () => {
        if (preview || await act('/previews', { request_id: newRequestId() })) onPreview();
      }}>{busy ? '미리보기 요청 중…' : launchLabel}</button>
      {error && <p role="alert" className="failure">{error}</p>}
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
      {error && <p role="alert" className="failure">{error}</p>}
      <PreviewPanel state={state} preview={preview} base={base} disabled={disabled || !available}
        open={panelOpen} onToggle={setPanelOpen} onReview={openReview} onSaved={load} />
      <DeliveryReview dialog={reviewDialog} state={state} preview={preview} generation={generation}
        base={base} disabled={disabled || !available} onSaved={load}
        onChecks={() => { reviewDialog.current.close(); setPanelOpen(true); }}
        onInspection={() => { reviewDialog.current.close(); onInspection(); }} />
    </>}
  </section>;
}
