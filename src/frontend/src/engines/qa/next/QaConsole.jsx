import React, { useEffect, useState } from 'react';
import { api, jsonRequest } from '../../../platform/shared/api.js';
import { available, finished, segment, selectRun, launchBody, streamRun, attempts, display, archiveTitle } from './run.js';
import './console.css';

const root = '/api/qa-next/runs';
export const labels = {
  queued: '대기', running: '실행 중', paused: '일시정지', held: '판정 보류',
  failed: '실패', passed: '자동 통과', stopped: '중단', pending: '미실행',
};
const commands = {pause: '일시정지', resume: '재개', stop: '중단'};
export const link = (reports, id) => (reports ? '/qa-next/reports' : '/qa-next')
  + (id ? '?run=' + encodeURIComponent(id) : '');
const path = id => root + '/' + segment(id);
const time = value => value ? new Date(value).toLocaleString('ko-KR') : '';

function Badge({status}) {
  return <span className="qa-state" data-state={status}>
    {Object.hasOwn(labels, status) ? labels[status] : '상태 미확인'}
  </span>;
}

function Evidence({id, image}) {
  if (!image) return null;
  if (!/^[A-Za-z0-9_-][A-Za-z0-9_.-]{0,120}\.png$/.test(image)) return <p>화면 파일명 오류</p>;
  let url;
  try { url = path(id) + '/images/' + segment(image); }
  catch { return <p>화면 경로를 확인할 수 없습니다.</p>; }
  return <a href={url} target="_blank" rel="noreferrer">
    <img src={url} alt="단계 실행 화면" loading="lazy" />
  </a>;
}

function Step({id, record}) {
  const {step, sequence, build, kind} = record;
  return <article>
    <div className="qa-line">
      <strong>{sequence}. {kind} · {display(step.requirement)} · {display(step.engine)}</strong>
      <small>{display(step.id)} · {time(step.at)}</small>
      <Badge status={step.status} />
    </div>
    {build && <details><summary>빌드 {build.slice(0, 12)}</summary><code>{build}</code></details>}
    <p>{display(step.action)}</p>
    <dl>
      <dt>기대 결과</dt><dd>{display(step.expected)}</dd>
      <dt>실제 결과</dt><dd>{display(step.actual)}</dd>
    </dl>
    <Evidence id={id} image={step.image} />
  </article>;
}

function Launch() {
  const [projects, setProjects] = useState([]);
  const [project, setProject] = useState('');
  const [rows, setRows] = useState([]);
  const [choice, setChoice] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [sending, setSending] = useState(false);
  const body = launchBody(rows, choice);
  useEffect(() => {
    let active = true;
    const url = project ? '/api/projects/' + segment(project) + '/generations' : '/api/projects';
    api(url).then(result => {
      if (!active) return;
      if (project) setRows(result.generations.filter(row => row.status === 'completed'));
      else setProjects(result.projects);
    }).catch(() => { if (active) setError('대상 목록을 불러오지 못했습니다.'); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [project]);
  async function submit(event) {
    event.preventDefault();
    if (!body || sending) return;
    setSending(true);
    try {
      const run = await api(root, jsonRequest('POST', body));
      if (!run?.id) throw new Error();
      location.assign(link(false, run.id));
    } catch {
      setSending(false);
      setError('시작 여부를 확인하지 못했습니다. 진행 목록과 생성본 승인 상태를 확인하세요.');
    }
  }
  return <form className="qa-launch" onSubmit={submit}>
    <label>프로젝트
      <select disabled={sending} value={project} onChange={event => {
        setLoading(true); setProject(event.target.value); setChoice(''); setRows([]); setError('');
      }}>
        <option value="">프로젝트 선택</option>
        {projects.map(row => <option key={row.id} value={row.id}>{display(row.title)} · {row.id}</option>)}
      </select>
    </label>
    <label>검사할 생성본
      <select value={choice} disabled={sending || !rows.length} onChange={event => setChoice(event.target.value)}>
        <option value="">{loading ? '조회 중' : project && !rows.length ? '완료된 생성본 없음' : '생성본 선택'}</option>
        {rows.map(row => <option key={row.id} value={row.id}>{time(row.created_at)} · {row.id}</option>)}
      </select>
    </label>
    <button disabled={!body || sending}>{sending ? '시작 요청 중' : '검사 시작'}</button>
    {error && <p className="failure" role="alert">{error}</p>}
  </form>;
}

export default function QaConsole({reports}) {
  const requested = new URLSearchParams(location.search).get('run');
  const [data, setData] = useState(null);
  const [offline, setOffline] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const run = data?.run;

  useEffect(() => {
    if (busy) return;
    let cancelled = false;
    let timer;
    let source;
    let streamingId;
    let lastEvent = 0;
    function watch(id) {
      if (streamingId === id) return;
      source?.close();
      streamingId = id;
      lastEvent = 0;
      if (!id || !window.EventSource) return;
      const stream = new EventSource(path(id) + '/events');
      source = stream;
      stream.onmessage = event => {
        if (cancelled || streamingId !== id) return;
        try {
          const snapshot = streamRun(event.data, id);
          const at = Date.now();
          lastEvent = at;
          setData(old => old?.run?.id === id ? { ...old, run: snapshot, at } : old);
          if (finished(snapshot.status)) stream.close();
        } catch { lastEvent = 0; }
      };
      stream.onerror = () => { if (streamingId === id) lastEvent = 0; };
    }
    async function update() {
      try {
        const rows = await api(root);
        const selected = selectRun(rows, requested, reports);
        let archived;
        if (requested && !selected && /^[0-9a-f-]{36}$/i.test(requested)) {
          try {
            archived = await api(path(requested));
            if (archived.id !== requested) throw new Error('Run mismatch');
          } catch (failure) {
            if (![404, 422].includes(failure.status)) throw failure;
          }
        }
        const current = selected ?? archived;
        if (cancelled) return;
        const before = lastEvent;
        const fresh = current && streamingId === current.id && Date.now() - before < 5000;
        const detail = archived ?? (current && !fresh ? await api(path(current.id)) : null);
        if (detail && detail.id !== current.id) throw new Error('Run mismatch');
        if (!cancelled) {
          const keep = fresh || (streamingId === current?.id && lastEvent > before);
          const at = Date.now();
          setData(old => ({rows, run: keep ? old?.run : detail, at}));
          watch(!reports && current && !finished(current.status) ? current.id : null);
          setOffline(false);
        }
      } catch {
        if (!cancelled) setOffline(true);
      } finally {
        if (!cancelled) timer = setTimeout(update, reports ? 8000 : 2000);
      }
    }
    update();
    return () => { cancelled = true; clearTimeout(timer); source?.close(); };
  }, [busy, reports, requested]);

  async function control(action) {
    if (action === 'stop' && !window.confirm('이 실행을 중단할까요?')) return;
    setError('');
    setBusy(true);
    try {
      const response = await fetch(path(run.id) + '/' + action, {
        method: 'POST', signal: AbortSignal.timeout(10000),
      });
      if (!response.ok) throw new Error();
    } catch {
      setError('요청 결과를 확인하지 못했습니다. 최신 상태를 확인해 주세요.');
    } finally {
      setOffline(true);
      setBusy(false);
    }
  }

  const steps = attempts(run?.steps ?? []);
  const done = finished(run?.status);
  const rows = data?.rows.filter(row => finished(row.status) === reports) ?? [];
  return <main className="qa-console">
    <header className="qa-line">
      <h1>독립 QA</h1>
      <nav className="qa-line" aria-label="검증 메뉴">
        <a href="/">연구실</a>
        <a href={link(false)} aria-current={!reports ? 'page' : undefined}>실시간 관제</a>
        <a href={link(true)} aria-current={reports ? 'page' : undefined}>결과 보고서</a>
      </nav>
    </header>
    {!reports && <Launch />}
    {data && <small>최근 조회 {time(data.at)} · 자동 검사 결과와 운영자 승인은 별개입니다.</small>}
    {offline && <p role="alert">최신 상태를 확인 중입니다. 연결되면 자동 갱신됩니다.</p>}
    {error && <p className="failure" role="alert">{error}</p>}
    {!data && !offline && <p>실행 기록을 불러오는 중입니다.</p>}
    {data && <div className="qa-grid">
      <aside>
        <h2>{reports ? '종료 이력' : '진행 중인 실행'} · {rows.length}</h2>
        {!rows.length && <p>표시할 실행이 없습니다.</p>}
        {rows.map(row => <a className="qa-row" href={link(reports, row.id)} key={row.id}
          aria-current={row.id === run?.id ? 'page' : undefined}>
          <strong>{archiveTitle(row)}</strong>
          <small>{time(row.created_at)}</small>
          <small>실행 {row.id.slice(0, 8)} · 수정 {row.repairs ?? 0}회</small>
          <Badge status={row.status} />
        </a>)}
      </aside>
      {!run && requested && <p>요청한 실행 기록을 찾을 수 없습니다.</p>}
      {run && <section>
        <div className="qa-line"><h2>{archiveTitle(run)}</h2><Badge status={run.status} /></div>
        <small>실행 {run.id} · {time(run.created_at)}</small>
        <p>승인 문서 {display(run.document_id)}<br />최초 생성본 {display(run.generation_id)}
          {run.result_generation_id && <><br />결과 생성본 {display(run.result_generation_id)}</>}
          {run.preflight_id && <><br />사전 실행 {display(run.preflight_id)}</>}
          {run.execution_failure_id && <><br />실행 실패 {display(run.execution_failure_id)}</>}
          <br />코드 수정 {run.repairs ?? 0}회</p>
        {run.status === 'held' ? <p role="status" className="qa-hold">
          <strong>보류 사유</strong> {display(run.reason)}<br />
          자동 판정이 확정되지 않았습니다. 단계별 실제 결과와 증거를 확인하세요.
        </p> : run.reason && <p>{display(run.reason)}</p>}
        <div className="qa-line qa-tools">
          {done !== reports && <a href={link(done, run.id)}>{done ? '보고서 열기' : '관제로 이동'}</a>}
          {reports && done && <>
            <a href={path(run.id) + '/report.pdf'} download>보고서 PDF</a>
            <a href={path(run.id) + '/evidence.zip'} download>증거 ZIP</a>
          </>}
          {!reports && available(run.status).map(action =>
            <button key={action} disabled={busy || offline} onClick={() => control(action)}>{commands[action]}</button>)}
        </div>
        <h2>단계별 기록 · {steps.length}</h2>
        {!steps.length && <p>기록된 단계가 없습니다.</p>}
        {(reports ? steps : [...steps].reverse()).map(record =>
          <Step key={run.id + '/' + record.sequence} id={run.id} record={record} />)}
      </section>}
    </div>}
  </main>;
}
