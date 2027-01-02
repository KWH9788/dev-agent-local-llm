"""Trusted development-only preview gateway; generated code has no host network or credentials."""
import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import json
import os
from pathlib import Path
import re
import signal
import socket
import subprocess
import sys
import threading
import time
from uuid import UUID, uuid4
from world_bank_preview import PATH as WORLD_BANK_PATH

ROOT=Path(__file__).resolve().parents[3]
PYTHON='python:3.12-slim-bookworm@sha256:34386ef0cb081344d7ec1c103ba398e6e9f64e9ab3a1509accc92a4e24a07258'
NODE='node:22-bookworm-slim@sha256:c3de60bf2f9dd0ac6370e6117950ff62d6e339527e7472301c9c78a017978392'
COMMAND=['bash',str(ROOT/'scripts/runtime/shared/backend-command.sh'),'delivery']
stop=threading.Event()


def run(command, data=None, timeout=20):
    result=subprocess.run(command,input=json.dumps(data).encode() if data is not None else None,
                          stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,check=True)
    return result.stdout.decode()


def cli(action, identifier=None, token=None, data=None):
    args=[action]+([str(identifier)] if identifier else [])+([str(token)] if token else [])
    if action=='next':args.append('--wait')
    return json.loads(run(COMMAND+args,data or {}))


TAILNET_IPV4 = ipaddress.IPv4Network('100.64.0.0/10')
TAILNET_INTERFACE = b'tailscale0\0'


def settings():
    values={}
    path=ROOT/'.env'
    keys=('BIND_ADDRESS','PREVIEW_PORT','PREVIEW_WORLD_BANK_GENERATION','PREVIEW_FRAME_ANCESTOR',
          'PREVIEW_TAILNET_CLIENTS')
    if path.exists():
        for line in path.read_text().splitlines():
            key,sep,value=line.partition('=')
            if sep and key in keys:
                values[key]=value.strip().strip('"\'')
    bind=os.environ.get('BIND_ADDRESS',values.get('BIND_ADDRESS','127.0.0.1'))
    address=ipaddress.ip_address(bind)
    port=int(os.environ.get('PREVIEW_PORT',values.get('PREVIEW_PORT','8089')))
    if not 1024<=port<=65535:
        raise ValueError('Invalid PREVIEW_PORT')
    world_bank=os.environ.get('PREVIEW_WORLD_BANK_GENERATION',values.get('PREVIEW_WORLD_BANK_GENERATION',''))
    ancestor=os.environ.get('PREVIEW_FRAME_ANCESTOR',values.get('PREVIEW_FRAME_ANCESTOR',''))
    clients=os.environ.get('PREVIEW_TAILNET_CLIENTS',values.get('PREVIEW_TAILNET_CLIENTS',''))
    if clients == 'all':
        tailnet_clients = TAILNET_IPV4
    else:
        tailnet_clients = frozenset(ipaddress.IPv4Address(value.strip()) for value in clients.split(',')) if clients else frozenset()
        if any(client not in TAILNET_IPV4 for client in tailnet_clients):
            raise ValueError('Tailnet preview clients require Tailscale IPv4 addresses')
    if tailnet_clients and (address not in TAILNET_IPV4 or not ancestor or world_bank):
        raise ValueError('Tailnet previews require a Tailscale IPv4 bind address and one frame origin')
    if ancestor:
        match=re.fullmatch(rf'http://{re.escape(bind)}:([0-9]{{4,5}})',ancestor)
        if (not match or not 1024<=int(match[1])<=65535 or int(match[1])==port
                or (not tailnet_clients and bind!='127.0.0.1')):
            raise ValueError('PREVIEW_FRAME_ANCESTOR must be the exact UI origin on a different port')
    return bind,port,str(UUID(world_bank)) if world_bank else None,ancestor or "'none'",tailnet_clients


def serve(identifier, output, bind, port, world_bank_generation=None, frame_ancestor="'none'", tailnet_clients=frozenset()):
    artifact=cli('claim',identifier)
    if not artifact:
        return
    token=artifact['preview']['token']
    storage=(artifact.get('implementation') or {}).get('storage')=='localStorage'
    world_bank=world_bank_generation is not None and str(artifact['id'])==world_bank_generation
    suffix = 'test' if tailnet_clients else 'localhost'
    hostname=f'preview-{uuid4().hex}.{suffix}' if storage or tailnet_clients else None
    expected_hosts=()
    if hostname:
        expected_hosts=(f'{hostname}:{port}',)
    elif world_bank:
        expected_hosts=(f'127.0.0.1:{port}',f'localhost:{port}')
    app=observer=None
    server=None
    active=threading.Event()
    slots=threading.BoundedSemaphore(4)
    observation_lock=threading.Lock()
    pending_observations=0
    restricted=['--read-only','--cap-drop','ALL','--security-opt','no-new-privileges',
                '--pids-limit','64','--memory','256m','--memory-swap','256m','--cpus','1',
                '--user',f'{os.getuid()}:{os.getgid()}',
                '--tmpfs','/tmp:rw,nosuid,nodev,noexec,size=32m']
    try:
        output.mkdir(parents=True,exist_ok=False)
        (output/'generation.json').write_text(json.dumps(artifact,default=str))
        # The extractor checks every filename and SHA256 without running customer code.
        runtime=run(['docker','run','--rm','-i','--network','none',*restricted,
            '-v',f'{ROOT}/scripts/runtime/shared/extract-generated.py:/extract.py:ro',
            '-v',f'{ROOT}/src/backend/dev_agent/platform/shared/artifacts.py:/artifacts.py:ro',
            '-v',f'{output}:/output','--entrypoint','python',PYTHON,'/extract.py','--prepare-application'],artifact).strip()
        image,executable,name=(PYTHON,'python','app.py') if runtime=='python-3.12-stdlib' else (NODE,'node','app.mjs')
        run(['docker','image','inspect',image])
        app=run(['docker','create','--network','none',*restricted,'-e','PYTHONDONTWRITEBYTECODE=1',
                 '-v',f'{output}/application:/app:ro','--workdir','/app','--entrypoint',executable,image,name]).strip()
        run(['docker','start',app])
        observer=run(['docker','run','-d','--network',f'container:{app}',*restricted,
                      '-v',f'{ROOT}/scripts/runtime/preview/preview-request.py:/request.py:ro',
                      '--entrypoint','python',PYTHON,'-c','import time; time.sleep(1900)']).strip()

        def request(method,path,body=b'',headers=None):
            return json.loads(run(['docker','exec','-i',observer,'python','/request.py'],
                                  {'method':method,'path':path,'body':base64.b64encode(body).decode(),
                                   'headers':headers or {}},timeout=8))

        for _attempt in range(20):
            if stop.is_set():
                return
            cli('heartbeat',identifier,token)
            try:
                request('GET','/')
                break
            except (subprocess.SubprocessError,ValueError):
                time.sleep(1)
        else:
            raise RuntimeError('Preview app did not start on loopback port 8080')

        class Handler(BaseHTTPRequestHandler):
            def do_request(self):
                nonlocal pending_observations
                host=self.headers.get('Host','').lower()
                if (expected_hosts and host not in expected_hosts) or (not expected_hosts and re.fullmatch(
                        r'preview-[0-9a-f]{32}\.(?:localhost|test)',host.split(':',1)[0].rstrip('.'))):
                    self.send_error(421)
                    return
                if not active.is_set() or not slots.acquire(timeout=8):
                    self.send_error(503)
                    return
                try:
                    if not storage and self.command=='OPTIONS' and self.headers.get('Origin')=='null' and self.headers.get('Access-Control-Request-Method'):
                        self.send_response(204)
                        self.send_header('Access-Control-Allow-Origin','null')
                        self.send_header('Access-Control-Allow-Methods','GET, POST, PUT, PATCH, DELETE, HEAD, OPTIONS')
                        self.send_header('Access-Control-Allow-Headers','Content-Type, Accept, X-API-Key, Authorization')
                        self.end_headers()
                        return
                    path=self.path
                    length=int(self.headers.get('Content-Length','0'))
                    if (not path.startswith('/') or path.startswith('//') or len(path)>2000
                            or not 0<=length<=65536 or self.headers.get('Transfer-Encoding')):
                        self.send_error(400)
                        return
                    route, _, query=path.partition('?')
                    observation=route==WORLD_BANK_PATH
                    if observation:
                        if not world_bank:
                            self.send_error(404)
                            return
                        if self.command!='GET' or length:
                            self.send_error(405)
                            return
                        try:
                            status, payload=json.loads(run(
                                [sys.executable, str(ROOT/'scripts/runtime/preview/world_bank_preview.py')], query, timeout=8))
                        except subprocess.TimeoutExpired:
                            status, payload=504, {'error':'upstream_timeout'}
                        value={'status':status,'content_type':'application/json'}
                        raw=json.dumps(payload).encode()
                    else:
                        value=request(self.command,path,self.rfile.read(length),dict(self.headers))
                        raw=base64.b64decode(value['body'])
                    if any(c in value['content_type'] for c in ('\r','\n')):
                        raise ValueError('Invalid content type')
                    self.send_response(value['status'])
                    self.send_header('Content-Type',value['content_type'])
                    self.send_header('Content-Length',str(len(raw)))
                    self.send_header('Cache-Control','no-store')
                    if not storage:
                        self.send_header('Access-Control-Allow-Origin','null')
                    self.send_header('X-Content-Type-Options','nosniff')
                    sandbox='sandbox allow-scripts allow-forms'
                    if storage:
                        sandbox+=' allow-same-origin'
                        self.send_header('Origin-Agent-Cluster','?1')
                    self.send_header('Content-Security-Policy',sandbox+"; default-src 'none'; script-src 'unsafe-inline' 'self'; style-src 'unsafe-inline' 'self'; img-src 'self' data:; connect-src 'self'; form-action 'self'; base-uri 'none'; worker-src 'none'; frame-ancestors "+frame_ancestor)
                    self.end_headers()
                    if self.command!='HEAD':
                        self.wfile.write(raw)
                    if not observation:
                        with observation_lock:
                            pending_observations += 1
                except (OSError,ValueError,subprocess.SubprocessError):
                    self.send_error(502,'Preview request failed')
                finally:
                    slots.release()
            do_GET=do_POST=do_PUT=do_PATCH=do_DELETE=do_HEAD=do_OPTIONS=do_request
            def log_message(self,*args):
                pass

        class PreviewServer(ThreadingHTTPServer):
            def server_bind(self):
                if tailnet_clients is TAILNET_IPV4:
                    # Only Tailscale policy authorizes connections in this mode.
                    self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, TAILNET_INTERFACE)
                super().server_bind()

            def verify_request(self, request, client_address):
                return not tailnet_clients or ipaddress.IPv4Address(client_address[0]) in tailnet_clients

        listen_address = '127.0.0.1' if not tailnet_clients and (storage or world_bank) else bind
        server=PreviewServer((listen_address,port),Handler)
        server.daemon_threads=True
        active.set()
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        cli('ready',identifier,token,{'port':port,'hostname':hostname})
        while not stop.wait(2):
            with observation_lock:
                observed, pending_observations = pending_observations, 0
            if not cli('heartbeat',identifier,token,{'observed_requests':observed}):
                break
            if run(['docker','inspect','--format','{{.State.Running}}',app]).strip()!='true':
                raise RuntimeError('Preview app exited')
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as error:
        cli('failed',identifier,token,{'error':str(error)[:1000]})
    finally:
        active.clear()
        if server:
            server.shutdown()
            server.server_close()
        for container in (observer,app):
            if container:
                subprocess.run(['docker','rm','-f',container],capture_output=True,timeout=15)
        cli('failed',identifier,token,{'error':'preview_session_stopped'})


def main():
    os.chdir(ROOT)
    os.umask(0o077)
    config=settings()
    output=Path(sys.argv[1]).resolve()
    output.mkdir(parents=True,exist_ok=True)
    signal.signal(signal.SIGTERM,lambda *_:stop.set())
    signal.signal(signal.SIGINT,lambda *_:stop.set())
    channel=uuid4().hex
    os.environ['DEV_AGENT_COMMAND_CHANNEL']=channel
    try:
        run(COMMAND+['--start',channel])
        work(output,*config)
    finally:
        subprocess.run(COMMAND+['--stop',channel],input=b'',stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=5)


def work(output,bind,port,world_bank_generation,frame_ancestor,tailnet_clients=frozenset()):
    while not stop.is_set():
        try:
            identifier=cli('next')
        except subprocess.CalledProcessError as exc:
            if stop.is_set() and exc.returncode in (130, 143, -signal.SIGINT, -signal.SIGTERM):
                return
            raise
        if identifier:
            UUID(identifier)
            serve(identifier,output/identifier,bind,port,world_bank_generation,frame_ancestor,tailnet_clients)


if __name__=='__main__':
    main()
