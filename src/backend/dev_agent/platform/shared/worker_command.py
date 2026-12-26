"""Reuse trusted command imports within one host worker's private session."""
import base64
from contextlib import redirect_stderr, redirect_stdout
import importlib
import io
import json
from pathlib import Path
import re
import socket
import socketserver
import sys
import threading
import time
import traceback

MODULES = {
    'execution': 'dev_agent.engines.development.execution.service',
    'verification': 'dev_agent.engines.qa.verification.service',
    'delivery': 'dev_agent.engines.qa.delivery.service',
}


def address(role, channel):
    if role not in MODULES or not re.fullmatch('[0-9a-f]{32}', channel):
        raise ValueError('Invalid worker command channel')
    return f'/tmp/dev-agent-{role}-{channel}.sock'


def dispatch(module, arguments, data):
    previous_argv, previous_stdin = sys.argv, sys.stdin
    output, errors = io.StringIO(), io.StringIO()
    code = 0
    with redirect_stdout(output), redirect_stderr(errors):
        try:
            sys.argv = [module.__name__, *arguments]
            sys.stdin = io.TextIOWrapper(io.BytesIO(data), encoding='utf-8')
            module.main()
        except SystemExit as error:
            code = error.code if isinstance(error.code,int) else int(error.code is not None)
            if error.code and not isinstance(error.code,int):print(error.code,file=sys.stderr)
        except Exception:
            code = 1
            traceback.print_exc()
        finally:
            sys.argv, sys.stdin = previous_argv, previous_stdin
    return {'code':code,'stdout':output.getvalue(),'stderr':errors.getvalue()}


def handler(invoke):
    lock = threading.Lock()
    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            try:
                request = json.loads(self.rfile.readline())
                arguments = request['arguments']
                if not isinstance(arguments,list) or not all(isinstance(arg,str) for arg in arguments):
                    raise ValueError('Invalid worker command arguments')
                data = base64.b64decode(request['stdin'],validate=True)
            except (ValueError,KeyError,TypeError):
                self.wfile.write(b'{"code":1,"stdout":"","stderr":"Invalid worker command request"}\n')
                return
            if arguments == ['--stop']:
                response = {'code':0,'stdout':'','stderr':''}
            else:
                with lock:
                    response = invoke(arguments,data)
            try:self.wfile.write(json.dumps(response,ensure_ascii=False).encode()+b'\n')
            except OSError:pass
            if arguments == ['--stop']:self.server.shutdown()
    return Handler


class Server(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True

    def server_bind(self):
        super().server_bind()
        Path(self.server_address).chmod(0o600)


def call(path, arguments, data):
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as connection:
        connection.connect(path)
        with connection.makefile('rwb') as stream:
            stream.write(json.dumps({'arguments':arguments,'stdin':base64.b64encode(data).decode()}).encode()+b'\n')
            stream.flush()
            return json.loads(stream.readline())


def main():
    action, role, channel = sys.argv[1:4]
    path = address(role,channel)
    if action == 'serve':
        module = importlib.import_module(MODULES[role])
        # Bind with owner-only access before any client can connect.
        import os
        previous_umask = os.umask(0o077)
        try:server = Server(path,handler(lambda args,data:dispatch(module,args,data)))
        finally:os.umask(previous_umask)
        try:
            with server:server.serve_forever(poll_interval=.1)
        finally:
            Path(path).unlink(missing_ok=True)
    elif action == 'client':
        response = call(path,sys.argv[4:],sys.stdin.buffer.read())
        if sys.argv[4:] == ['--stop']:
            deadline = time.monotonic()+2
            while Path(path).exists() and time.monotonic()<deadline:time.sleep(.01)
            if Path(path).exists():raise RuntimeError('Worker command session did not stop')
        sys.stdout.write(response['stdout'])
        sys.stderr.write(response['stderr'])
        raise SystemExit(response['code'])
    else:raise ValueError('Unknown worker command mode')


if __name__ == '__main__':main()
