import React, { useEffect, useState } from 'react';

const modelLabels = {
  available: 'API 응답·지정 모델 확인',
  not_configured: '연결 설정 필요',
  invalid_configuration: '연결 설정 오류',
  unavailable: '응답 확인 실패',
  model_mismatch: '지정 모델 확인 실패',
};
const date = value => value ? new Date(value).toLocaleString() : '기록 없음';
function duration(seconds) {
  if (seconds == null) return '—';
  return `${Math.floor(seconds / 3600)}시간 ${Math.floor(seconds % 3600 / 60)}분 ${seconds % 60}초`;
}

export default function Dashboard() {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [lastSuccess, setLastSuccess] = useState(null);
  useEffect(() => {
    let active = true;
    let timer;
    let controller;
    async function load() {
      controller = new AbortController();
      try {
        const response = await fetch('/api/status', {
          cache: 'no-store', signal: AbortSignal.any([controller.signal, AbortSignal.timeout(10000)]),
        });
        if (!response.ok) throw new Error();
        const next = await response.json();
        if (active) { setData(next); setLastSuccess(next.checked_at); setError(''); }
      } catch {
        if (active) { setData(null); setError('상태를 갱신하지 못했습니다. 현재 상태는 확인할 수 없습니다.'); }
      } finally {
        if (active) timer = setTimeout(load, 10000);
      }
    }
    load();
    return () => { active = false; clearTimeout(timer); controller?.abort(); };
  }, []);
  const stats = data?.statistics;
  const model = data?.document_model;
  const connected = data?.database.status === 'ok' && model?.status === 'available';
  const unknown = error ? '확인 불가' : '확인 중';
  return <main>
    <header><p className="eyebrow">LOCAL DEVELOPMENT AGENT</p><h1>서비스 상황판</h1>
      <p>이 서비스 인스턴스에서 직접 확인한 상태입니다. 조회 후 10초마다 다시 확인합니다.</p>
      <a href="/projects">이 인스턴스의 프로젝트 채팅 열기</a></header>
    <p className={data && connected ? 'healthy' : 'muted'} role="status">
      {data ? connected ? '조회한 API·DB·문서 모델 API 정상' : '확인이 필요한 항목이 있습니다' : unknown}
    </p>
    {error && <p className="failure" role="alert">{error}</p>}
    <p className="muted">최근 성공한 상태 조회: {lastSuccess ? date(lastSuccess) : '아직 없음'}</p>
    <div className="service-grid">
      <section aria-label="API 상태"><h2>API 프로세스</h2>
        <p className={data ? 'healthy' : 'muted'}>{data ? '응답 정상' : unknown}</p>
        <dl><dt>프로세스 시작</dt><dd>{data ? date(data.api.started_at) : '—'}</dd>
          <dt>배포 버전</dt><dd>{data?.api.revision ?? '확인 불가'}</dd>
          <dt>화면 버전</dt><dd>{import.meta.env.VITE_APP_REVISION || 'unknown'}</dd>
          <dt>가동 시간</dt><dd>{duration(data?.api.uptime_seconds)}</dd></dl>
      </section>
      <section aria-label="데이터베이스 상태"><h2>PostgreSQL</h2>
        <p className={data?.database.status === 'ok' ? 'healthy' : 'failure'}>
          {data ? data.database.status === 'ok' ? '실제 조회 성공' : '연결·조회 실패' : unknown}
        </p><p className="muted">연결과 프로젝트·대화 집계를 함께 확인합니다.</p>
      </section>
      <section aria-label="문서 모델 상태"><h2>문서 모델 API</h2>
        <p className={model?.status === 'available' ? 'healthy' : 'muted'}>{model ? modelLabels[model.status] ?? '확인 불가' : unknown}</p>
        <p className="model-name">{model?.name ?? '—'}</p>
        <p className="muted">서버 health와 모델 목록을 조회합니다. 실제 문장 생성 성공을 뜻하지 않습니다.</p>
      </section>
    </div>
    <section aria-label="프로젝트와 대화 집계"><h2>현재 DB의 프로젝트·대화</h2>
      <dl className="statistics">
        {[['프로젝트', 'projects'], ['전체 질문', 'turns'], ['응답 저장 대기', 'pending'],
          ['응답 저장 완료', 'completed'], ['응답 실패 기록', 'failed']].map(([label, key]) =>
          <div key={key}><dt>{label}</dt><dd>{stats ? stats[key].toLocaleString() : '—'}</dd></div>)}
      </dl><p className="muted">최근 응답 저장: {stats ? date(stats.last_response_at) : '확인 불가'}</p>
      <p className="muted">대기·완료·실패는 요청의 저장 상태이며 실패는 누적 이력입니다. 다른 인스턴스의 DB와 합산하지 않습니다.</p>
    </section>
    <p className="muted">요구사항 문서 생성·편집·버전별 승인은 프로젝트 화면에서 사용할 수 있습니다. 승인본 기반 앱 생성·격리 실행·독립 HTTP 검증과 수정 이력도 프로젝트 화면에서 확인할 수 있습니다. 게임·브라우저 자동 검증과 운영자 납품 승인은 후속 구현입니다. GPU 사용률·두 장비 상태·호스트 재부팅 복구는 이 화면에서 측정하지 않습니다.</p>
  </main>;
}
