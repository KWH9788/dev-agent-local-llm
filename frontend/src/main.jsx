import React, { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import './style.css';

function App() {
  const [state, setState] = useState({ status: 'checking' });
  const [checkedAt, setCheckedAt] = useState(null);
  useEffect(() => {
    let active = true;
    const controller = new AbortController();
    async function check() {
      try {
        const response = await fetch('/api/health/ready', {
          signal: AbortSignal.any([controller.signal, AbortSignal.timeout(5000)]),
          cache: 'no-store',
        });
        const data = await response.json();
        if (active) setState(response.ok ? data : { status: 'unavailable' });
      } catch {
        if (active) setState({ status: 'unavailable' });
      } finally {
        if (active) setCheckedAt(new Date().toLocaleTimeString());
      }
    }
    check();
    const timer = setInterval(check, 10000);
    return () => { active = false; controller.abort(); clearInterval(timer); };
  }, []);
  const healthy = state.status === 'ok';
  return <main>
    <p className="eyebrow">LOCAL DEVELOPMENT AGENT</p>
    <h1>로컬 개발 시스템</h1>
    <p>상시 운영 기반 · 서비스 상태</p>
    <section aria-live="polite">
      <h2>{state.status === 'checking' ? '연결 확인 중' : healthy ? '서비스 정상' : '서비스 확인 필요'}</h2>
      <dl><dt>API · 데이터베이스</dt><dd>{healthy ? '연결됨' : '확인 중 또는 연결 불가'}</dd>
      <dt>모델 서버</dt><dd>아직 연결하지 않음</dd>
      <dt>최근 확인</dt><dd>{checkedAt ?? '대기 중'} · 10초마다 갱신</dd></dl>
    </section>
    <p>인터뷰·요구사항 승인·앱 생성 기능은 준비 중입니다.</p>
  </main>;
}

createRoot(document.getElementById('root')).render(<App />);
