import React, { useEffect, useState } from 'react';
import { api } from '../../shared/api.js';

const roles = { document: '인터뷰·문서 모델', code: '코드·검증 모델' };

export function RuntimeState({ state }) {
  if (state?.mode !== 'automatic') return null;
  const preparing = state.status === 'preparing' || state.status === 'restoring';
  return <aside aria-label="모델 자동 준비" aria-live="polite">
    {preparing ? <p role="status">{roles[state.target_role]}{state.status === 'restoring' ? ' 복구 중' : ' 준비 중'}입니다. {state.status === 'restoring'
      ? '모델 전환에 실패해 이전 모델을 복구하고 있습니다. 실패한 작업을 자동 재시도하거나 성공으로 처리하지 않습니다.'
      : '모델 준비는 최대 10분까지 기다립니다. 준비가 끝나면 요청한 작업을 이어갑니다.'}</p>
      : state.status === 'ready' ? <p className="muted">{roles[state.active_role]} 준비됨 · 다음 작업에 필요한 모델을 자동으로 준비합니다.</p>
        : state.status === 'idle' ? <p className="muted">작업을 요청하면 필요한 모델을 자동으로 준비합니다.</p>
          : <p className="failure" role="status">모델 자동 준비 상태를 확인할 수 없습니다. 작업 실패 시 입력과 기존 기록은 보존됩니다.</p>}
  </aside>;
}

export default function ModelRuntime() {
  const [state, setState] = useState(null);
  useEffect(() => {
    let active = true;
    async function load() {
      try {
        const next = await api('/api/model-runtime');
        if (active) setState(next);
      } catch { if (active) setState(previous => previous?.mode === 'automatic' ? { mode: 'automatic', status: 'unavailable' } : null); }
    }
    load();
    const timer = setInterval(load, 2500);
    return () => { active = false; clearInterval(timer); };
  }, []);
  return <RuntimeState state={state} />;
}
