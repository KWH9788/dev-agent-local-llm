"""Trusted commands preserve byte input, failures and request/session boundaries."""
import json
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from uuid import uuid4

from dev_agent.platform.shared import worker_command as command


class WorkerCommandTests(unittest.TestCase):
    def test_dispatch_preserves_raw_stdin_and_restores_process_state(self):
        previous_argv,previous_stdin,previous_stdout,previous_stderr=sys.argv,sys.stdin,sys.stdout,sys.stderr
        def main():
            self.assertEqual(sys.argv,['probe','read','한글'])
            self.assertEqual(sys.stdin.buffer.read(),b'\xff\x00\n')
            print('응답')
            print('diagnostic',file=sys.stderr)
        result=command.dispatch(types.SimpleNamespace(__name__='probe',main=main),['read','한글'],b'\xff\x00\n')
        self.assertEqual(result,{'code':0,'stdout':'응답\n','stderr':'diagnostic\n'})
        self.assertIs(sys.argv,previous_argv);self.assertIs(sys.stdin,previous_stdin)
        self.assertIs(sys.stdout,previous_stdout);self.assertIs(sys.stderr,previous_stderr)

    def test_failed_command_does_not_poison_the_next_command(self):
        def main():
            if sys.argv[1]=='fail':raise ValueError('failed request')
            print('next request')
        module=types.SimpleNamespace(__name__='probe',main=main)
        failed=command.dispatch(module,['fail'],b'')
        self.assertEqual(failed['code'],1)
        self.assertIn('ValueError: failed request',failed['stderr'])
        self.assertEqual(command.dispatch(module,['next'],b''),{'code':0,'stdout':'next request\n','stderr':''})

    def test_exit_code_is_preserved(self):
        def main():raise SystemExit(7)
        result=command.dispatch(types.SimpleNamespace(__name__='probe',main=main),[],b'')
        self.assertEqual(result['code'],7)

    def test_roles_and_channels_are_closed(self):
        for role,channel in [('arbitrary','a'*32),('execution','../path'),('verification',''),('delivery','A'*32)]:
            with self.subTest(role=role,channel=channel),self.assertRaises(ValueError):command.address(role,channel)
        self.assertEqual(command.address('execution','a'*32),'/tmp/dev-agent-execution-'+('a'*32)+'.sock')

    def test_private_socket_keeps_responses_separate_and_stops(self):
        with tempfile.TemporaryDirectory() as root:
            path=str(Path(root)/'command.sock')
            seen=[]
            active=peak=0
            def invoke(args,data):
                nonlocal active,peak
                active+=1;peak=max(peak,active)
                time.sleep(.01)
                seen.append((args,data))
                active-=1
                return {'code':0,'stdout':args[0],'stderr':''}
            previous=os.umask(0o077)
            try:server=command.Server(path,command.handler(invoke))
            finally:os.umask(previous)
            with server:
                thread=threading.Thread(target=server.serve_forever,kwargs={'poll_interval':.01})
                thread.start()
                try:
                    self.assertEqual(Path(path).stat().st_mode&0o777,0o600)
                    for name in ('first','second'):
                        self.assertEqual(command.call(path,[name],b'\xff\n')['stdout'],name)
                    self.assertEqual(seen,[(['first'],b'\xff\n'),(['second'],b'\xff\n')])
                    with ThreadPoolExecutor(max_workers=2) as pool:
                        responses=list(pool.map(lambda name:command.call(path,[name],b'')['stdout'],('third','fourth')))
                    self.assertEqual(responses,['third','fourth'])
                    self.assertEqual(peak,1)
                    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as raw:
                        raw.connect(path);raw.sendall(b'{"arguments":[1],"stdin":""}\n')
                        self.assertEqual(json.loads(raw.makefile('rb').readline())['code'],1)
                    self.assertEqual(len(seen),4)
                    self.assertEqual(command.call(path,['--stop'],b'')['code'],0)
                finally:
                    server.shutdown();thread.join(timeout=2)
                self.assertFalse(thread.is_alive())

    def test_stop_client_waits_for_socket_removal(self):
        channel=uuid4().hex
        path=command.address('execution',channel)
        with command.Server(path,command.handler(lambda *_:None)) as server:
            def serve():
                try:server.serve_forever(poll_interval=.01)
                finally:Path(path).unlink(missing_ok=True)
            thread=threading.Thread(target=serve)
            thread.start()
            try:
                result=subprocess.run([sys.executable,'-m',command.__name__,'client','execution',channel,'--stop'],
                    input=b'',capture_output=True,timeout=3)
                self.assertEqual(result.returncode,0,result.stderr)
                self.assertFalse(Path(path).exists())
            finally:
                server.shutdown();thread.join(timeout=2)

    def test_stop_does_not_wait_behind_a_running_command(self):
        started,release=threading.Event(),threading.Event()
        def invoke(*_):
            started.set();release.wait(timeout=3)
            return {'code':0,'stdout':'','stderr':''}
        with tempfile.TemporaryDirectory() as root:
            path=str(Path(root)/'command.sock')
            with command.Server(path,command.handler(invoke)) as server:
                thread=threading.Thread(target=server.serve_forever,kwargs={'poll_interval':.01})
                thread.start()
                with ThreadPoolExecutor(max_workers=2) as pool:
                    pending=pool.submit(command.call,path,['running'],b'')
                    try:
                        self.assertTrue(started.wait(timeout=2))
                        stopping=pool.submit(command.call,path,['--stop'],b'')
                        self.assertEqual(stopping.result(timeout=2)['code'],0)
                        self.assertFalse(pending.done())
                    finally:
                        release.set();server.shutdown();thread.join(timeout=2)
                    self.assertEqual(pending.result(timeout=2)['code'],0)
