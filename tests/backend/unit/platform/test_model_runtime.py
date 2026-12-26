"""Role lifecycle, HTTP authentication and inference boundaries without real Docker."""
import copy
import json
import os
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from unittest.mock import patch

from dev_agent.engines.development.generation import code_model
from dev_agent.platform.models import model
from dev_agent.platform.models import model_manager
from dev_agent.platform.models import model_runtime
from tests.unit.requirements.test_interview import ModelHandler


class Operations:
    def __init__(self):
        self.online = {'document'}
        self.events = []
        self.fail = set()
        self.gate = None
        self.configuration_changed = False

    def validate(self):
        if self.configuration_changed:
            raise ValueError('configuration drift')

    def ready(self, role):
        return role in self.online

    def stop(self, role):
        self.events.append(('stop', role))
        self.online.discard(role)

    def start(self, role):
        self.events.append(('start', role))
        if self.gate:
            self.gate.wait(2)
        if role in self.fail:
            raise RuntimeError('start failed')
        self.online.add(role)


class ManagerTests(unittest.TestCase):
    def setUp(self):
        self.operations = Operations()
        self.manager = model_manager.Manager(self.operations, ready_timeout=.05, poll_seconds=.001)

    def settled(self):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            state = self.manager.status()
            if state['status'] not in ('preparing', 'restoring'):
                return state
            time.sleep(.001)
        self.fail('controller did not settle')

    def test_document_code_document_switch_and_ready_role_reuse(self):
        self.assertEqual(self.manager.prepare('document')['status'], 'ready')
        self.assertEqual(self.operations.events, [])
        self.manager.prepare('code')
        self.assertEqual(self.settled()['active_role'], 'code')
        events = list(self.operations.events)
        self.manager.prepare('code')
        self.assertEqual(self.operations.events, events)
        self.manager.prepare('document')
        self.assertEqual(self.settled()['active_role'], 'document')
        self.assertEqual(self.operations.events, [('stop','document'), ('stop','code'), ('start','code'),
                                                 ('stop','code'), ('stop','document'), ('start','document')])

    def test_duplicate_demand_shares_transition_and_other_role_cannot_interrupt(self):
        self.operations.gate = threading.Event()
        first = self.manager.prepare('code')
        self.assertEqual(self.manager.prepare('code')['transition_id'], first['transition_id'])
        with self.assertRaises(BlockingIOError):
            self.manager.prepare('document')
        self.operations.gate.set()
        self.assertEqual(self.settled()['active_role'], 'code')

    def test_failed_code_start_restores_document_without_claiming_code_ready(self):
        self.operations.fail.add('code')
        token = self.manager.prepare('code')['transition_id']
        state = self.settled()
        self.assertEqual((state['active_role'], state['failed_transition']), ('document',token))
        self.assertIsNone(self.manager.prepare('document')['transition_id'])
        self.assertNotIn('code', self.operations.online)

    def test_failed_recovery_and_readiness_timeout_remain_failures(self):
        self.operations.fail.update(('code','document'))
        self.manager.prepare('code')
        self.assertEqual(self.settled()['error'], 'model_recovery_failed')
        self.operations.fail.clear()
        with patch.object(self.operations, 'ready', return_value=False):
            self.manager.prepare('code')
            self.assertEqual(self.settled()['status'], 'failed')

    def test_changed_configuration_and_unknown_role_cannot_execute_commands(self):
        self.operations.configuration_changed = True
        self.manager.prepare('code')
        self.assertEqual(self.settled()['error'], 'model_configuration_changed')
        self.assertEqual(self.operations.events, [])
        with self.assertRaises(ValueError):
            self.manager.prepare('anything; docker rm')


class RuntimeHTTPTests(unittest.TestCase):
    def setUp(self):
        self.operations = Operations()
        self.manager = model_manager.Manager(self.operations, ready_timeout=.1, poll_seconds=.001)
        self.token = 'private-test-token-' + 'x'*32
        self.server = ThreadingHTTPServer(('127.0.0.1',0), model_manager.handler(self.manager,self.token))
        self.thread = threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()
        self.env = patch.dict(os.environ, {'MODEL_MANAGER_URL':f'http://127.0.0.1:{self.server.server_port}/v1',
            'MODEL_MANAGER_ALLOWED_IP':'127.0.0.1','MODEL_MANAGER_TOKEN':self.token})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.addCleanup(self.close)

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def test_role_http_switch_and_public_status_never_expose_credentials(self):
        model_runtime.prepare('code')
        self.assertEqual(self.operations.online, {'code'})
        model_runtime.prepare('document')
        self.assertEqual(self.operations.online, {'document'})
        status = model_runtime.status()
        self.assertEqual(status['active_role'],'document')
        self.assertNotIn(self.token,json.dumps(status))
        self.assertNotIn('transition_id',status)

    def test_auth_and_command_or_path_payloads_are_rejected(self):
        base=os.environ['MODEL_MANAGER_URL']
        cases=[({'role':'code'},'wrong',401), ({'role':'code','command':'anything'},self.token,400),
               ({'role':'other'},self.token,400)]
        for body,auth,expected in cases:
            request=urllib.request.Request(base+'/prepare',data=json.dumps(body).encode(),headers={'Authorization':'Bearer '+auth})
            with self.assertRaises(urllib.error.HTTPError) as caught:
                urllib.request.urlopen(request,timeout=3)
            self.assertEqual(caught.exception.code,expected)
        self.assertEqual(self.operations.events,[])

    def test_failure_and_controller_restart_never_report_readiness(self):
        self.operations.fail.add('code')
        with self.assertRaisesRegex(model.ModelError,'model_preparation_failed'):
            model_runtime.prepare('code')
        with patch.object(model_runtime,'request',side_effect=[
                {'status':'preparing','transition_id':'old'}, {'status':'idle','transition_id':None}]), \
                patch.object(model_runtime.time,'sleep'):
            with self.assertRaisesRegex(model.ModelError,'model_preparation_interrupted'):
                model_runtime.prepare('code')

    def test_deadline_missing_token_and_direct_mode(self):
        with patch.object(model_runtime,'PREPARATION_TIMEOUT',0):
            with self.assertRaisesRegex(model.ModelError,'model_preparation_timeout'):
                model_runtime.prepare('document')
        with patch.dict(os.environ,{'MODEL_MANAGER_TOKEN':''}):
            with self.assertRaisesRegex(model.ModelError,'model_manager_configuration'):
                model_runtime.prepare('document')
        with patch.dict(os.environ,{'MODEL_MANAGER_URL':''}), patch.object(model_runtime,'request') as network:
            model_runtime.prepare('code')
            self.assertEqual(model_runtime.status(),{'mode':'direct'})
            network.assert_not_called()

    def test_document_transport_prepares_role_before_exactly_one_generation(self):
        server=ThreadingHTTPServer(('127.0.0.1',0),ModelHandler)
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        ModelHandler.mode='ok'
        ModelHandler.requests=[]
        self.operations.online={'code'}
        try:
            with patch.dict(os.environ,{'DOCUMENT_MODEL_URL':f'http://127.0.0.1:{server.server_port}/v1',
                                       'DOCUMENT_MODEL_ALLOWED_IP':'127.0.0.1'}):
                self.assertTrue(model.generate([{'role':'user','content':'synthetic business question'}]))
            self.assertEqual(len(ModelHandler.requests),1)
            self.assertEqual(self.operations.online,{'document'})
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_code_transport_is_not_called_when_preparation_fails(self):
        with patch.dict(os.environ,{'CODE_MODEL_URL':'http://127.0.0.1:1/v1','CODE_MODEL_ALLOWED_IP':'127.0.0.1'}), \
                patch.object(model_runtime,'prepare',side_effect=model.ModelError('model_preparation_failed')), \
                patch('urllib.request.OpenerDirector.open') as inference:
            with self.assertRaisesRegex(model.ModelError,'model_preparation_failed'):
                code_model.request_json('synthetic prompt',{})
            inference.assert_not_called()


class ConfigurationTests(unittest.TestCase):
    def test_private_fixed_roles_and_compose_digest_are_required(self):
        node={'compose':'/configured/model.yaml','environment':'/configured/model.env','sha256':'a'*64}
        config={'roles':{role:{'url':f'http://100.120.80.79:{port}/v1','nodes':[dict(node),{**node,'ssh':'data@10.100.224.1'}]}
                         for role,port in (('document',8000),('code',8001))}}
        operations=model_manager.FixedModels(config)
        with patch.object(operations,'run',return_value=b'changed config') as run:
            with self.assertRaises(ValueError):
                operations.validate()
            self.assertEqual(run.call_count,1)
        for address in ('http://8.8.8.8:8000/v1','http://0.0.0.0:8000/v1','http://user:secret@127.0.0.1:8000/v1'):
            changed=copy.deepcopy(config)
            changed['roles']['document']['url']=address
            with self.assertRaises(ValueError):
                model_manager.FixedModels(changed)
