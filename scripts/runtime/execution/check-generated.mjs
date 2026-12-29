import { spawn } from 'node:child_process';
import { connect } from 'node:net';
import { run as runTests } from 'node:test';

if (process.getuid() === 0) throw new Error('Generated code must run as a non-root user');
const phase = process.argv[2];

async function command(args, timeout) {
  const child = spawn(process.execPath, args, { stdio: 'inherit' });
  const timer = setTimeout(() => child.kill('SIGKILL'), timeout);
  const code = await new Promise((resolve, reject) => {
    child.on('error', reject);
    child.on('exit', (code, signal) => resolve(signal ? 124 : code));
  });
  clearTimeout(timer);
  if (code !== 0) process.exit(code);
}

if (phase === 'build') {
  await command(['--check', 'app.mjs'], 4000);
  await command(['--check', 'test_app.mjs'], 4000);
  await command(['--input-type=module', '-e', 'await import("/work/app.mjs")'], 4000);
  console.log('PASS: Node source parses and app imports');
} else if (phase === 'startup') {
  const child = spawn(process.execPath, ['app.mjs'], { stdio: 'inherit' });
  const deadline = Date.now() + 20000;
  try {
    let listening = false;
    while (Date.now() < deadline) {
      if (child.exitCode !== null || child.signalCode) throw new Error('Application exited during startup');
      listening = await new Promise(resolve => {
        const socket = connect({ host: '127.0.0.1', port: 8080 });
        const done = value => { socket.destroy(); resolve(value); };
        socket.setTimeout(500, () => done(false));
        socket.on('connect', () => done(true));
        socket.on('error', () => done(false));
      });
      if (listening) break;
      await new Promise(resolve => setTimeout(resolve, 200));
    }
    if (!listening) throw new Error('Application did not start within 20 seconds');
    console.log('PASS: application started on 127.0.0.1:8080');
  } finally {
    child.kill('SIGKILL');
  }
} else if (phase === 'tests') {
  let executed = 0;
  let successful = true;
  for await (const event of runTests({ files: ['/work/test_app.mjs'], isolation: 'none', execArgv: [] })) {
    const data = event.data;
    if (event.type === 'test:stdout') process.stdout.write(data.message);
    if (event.type === 'test:stderr') process.stderr.write(data.message);
    if (event.type === 'test:pass' && data.file && data.details.type === 'test' && !data.skip && !data.todo) {
      executed++;
      console.log('PASS:', data.name);
    }
    if (event.type === 'test:fail') {
      successful = false;
      console.error('FAIL:', data.name, data.details.error?.message ?? '');
    }
    if (event.type === 'test:summary' && !data.success) successful = false;
  }
  console.log(`Executed ${executed} Node tests`);
  process.exitCode = successful && executed > 0 ? 0 : 1;
} else {
  throw new Error('Unknown execution phase');
}
