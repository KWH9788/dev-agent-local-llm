"""Run the real browser probe with a synthetic, isolated transport contract."""
import functools
import json
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from threading import Thread
import unittest


RUNTIME = Path(__file__).resolve().parents[3] / 'scripts/runtime/verification'
PATH = '/public/tides'
APP = """<!doctype html>
<label>Port <input value="east"></label><button>Read</button><p></p>
<script>
let latest = 0;
document.querySelector('button').onclick = async () => {
    const id = ++latest;
    const port = document.querySelector('input').value;
    try {
        const response = await fetch('@@PATH@@?' + new URLSearchParams({port}));
        if (!response.ok) throw new Error('HTTP failure');
        const data = await response.json();
        if (@@GUARD@@) return;
        document.querySelector('p').textContent = data.height === undefined ? '@@EMPTY@@' :
            data.source === undefined ? data.height : `Tide: @@HEIGHT@@ m. Source: @@SOURCE@@`;
    } catch {
        if (@@GUARD@@) return;
        document.querySelector('p').textContent = '@@ERROR@@';
    }
};
</script>
"""


def fixture(number, port, body, *, status=200, hold=False):
    return {'op':'public_data_fixture','fixture':number,'query':{'port':port},'body':body,'status':status,'hold':hold}


def operation(name, number):
    return {'op':f'public_data_{name}','fixture':number}


def click(port):
    return [{'op':'fill','target':{'by':'label','value':'Port'},'value':port},
            {'op':'click','target':{'by':'role','value':'button','name':'Read'}}]


def expect(value):
    return {'op':'expect','target':{'by':'role','value':'paragraph'},'property':'text','value':value}


def visible_text(value):
    return {'op':'expect','target':{'by':'text_fragment','value':value},'property':'visible','value':True}


class PublicDataBrowserTests(unittest.TestCase):
    def run_probe(self, steps, *, path=PATH, guard='id !== latest', height='${data.height}', source='${data.source}',
                  empty='No observation', error='Read failed'):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            app_html=APP.replace('@@PATH@@',path).replace('@@GUARD@@',guard)
            app_html=app_html.replace('@@HEIGHT@@',height).replace('@@SOURCE@@',source)
            (root/'index.html').write_text(app_html.replace('@@EMPTY@@',empty).replace('@@ERROR@@',error),encoding='utf-8')
            shutil.copy(RUNTIME/'probe-browser.py',root/'probe.py')
            shutil.copy(RUNTIME/'probe-verification.py',root/'http_probe.py')
            handler=functools.partial(SimpleHTTPRequestHandler,directory=root)
            with ThreadingHTTPServer(('127.0.0.1',8080),handler) as app:
                worker=Thread(target=app.serve_forever,daemon=True)
                worker.start()
                try:
                    result=subprocess.run([sys.executable,str(root/'probe.py')],check=True,capture_output=True,text=True,
                        input=json.dumps({'id':'check','public_data_path':PATH,'steps':steps}),timeout=35)
                finally:
                    app.shutdown()
                    worker.join()
            return json.loads(result.stdout)

    def test_observes_fixed_path_and_rejects_another_path(self):
        steps=[fixture(1,'east','{"height":12}'),*click('east'),operation('observe',1),expect('12')]
        valid=self.run_probe(steps)
        self.assertEqual(valid['responses'][3]['actual']['matched'],True)
        self.assertEqual(valid['responses'][4]['actual'],'12')
        wrong=self.run_probe(steps[:-1],path='/public/tide')
        self.assertEqual(wrong['responses'][3]['actual'],
                         {'matched':False,'requests':['http://127.0.0.1:8080/public/tide?port=east']})

    def test_holds_old_success_or_error_until_new_result(self):
        for status in (200,504):
            with self.subTest(status=status):
                latest='Tide: 8 m. Source: West station'
                steps=[fixture(1,'east','{"height":12,"source":"East station"}',status=status,hold=True),
                       *click('east'),operation('observe',1),
                       fixture(2,'west','{"height":8,"source":"West station"}'),
                       *click('west'),operation('observe',2),expect(latest),
                       operation('release',1),expect(latest)]
                healthy=self.run_probe(steps)
                self.assertEqual(healthy['responses'][-1]['actual'],latest)
                self.assertFalse(any(result['error'] for result in healthy['responses']))
                self.assertEqual(healthy['console_errors'],[])
                stale=self.run_probe(steps,guard='false')
                self.assertTrue(stale['responses'][-4]['actual']['matched'])
                self.assertEqual(stale['responses'][-3]['actual'],latest)
                self.assertEqual(stale['responses'][-1]['error'],'Observation timeout: text')
                self.assertEqual(stale['responses'][-1]['actual'],
                                 'Tide: 12 m. Source: East station' if status==200 else 'Read failed')

    def test_distinguishes_displayed_value_and_source_from_matching_request(self):
        steps=[fixture(1,'east','{"height":731,"source":"Harbor Authority"}'),*click('east'),
               operation('observe',1),visible_text('731'),visible_text('Harbor Authority')]
        for defect, expected in (({}, [True,True]), ({'height':'731.5'}, [False,True]),
                                 ({'height':'1,731'}, [False,True]), ({'source':'Local estimate'}, [True,False])):
            with self.subTest(defect=defect):
                result=self.run_probe(steps,**defect)
                self.assertTrue(result['responses'][3]['actual']['matched'])
                self.assertEqual([row['actual'] for row in result['responses'][4:]],expected)
                self.assertEqual([row['error'] for row in result['responses'][4:]],
                                 ['' if visible else 'Observation timeout: visible' for visible in expected])
        steps[-2]=visible_text('1731')
        result=self.run_probe(steps,height='1,731')
        self.assertTrue(result['responses'][-2]['actual'])

    def test_empty_malformed_and_timeout_responses(self):
        steps=[]
        for number,(status,body,text) in enumerate(((200,'{}','No observation'),
                (200,'{','Read failed'),(504,'{}','Read failed')),1):
            steps.extend([fixture(number,'east',body,status=status),*click('east'),operation('observe',number),expect(text)])
        result=self.run_probe(steps)
        self.assertFalse(any(row['error'] for row in result['responses']))
        self.assertEqual(result['console_errors'],[])

    def test_distinguishes_empty_and_failed_lookups_with_the_same_query(self):
        for status, expected, incorrect in ((200,'No observation','Read failed'), (502,'Read failed','No observation')):
            with self.subTest(status=status):
                steps=[fixture(1,'east','{}',status=status),*click('east'),operation('observe',1),visible_text(expected)]
                normal=self.run_probe(steps)
                swapped=self.run_probe(steps,empty='Read failed',error='No observation')
                self.assertTrue(normal['responses'][-2]['actual']['matched'])
                self.assertTrue(normal['responses'][-1]['actual'])
                self.assertTrue(swapped['responses'][-2]['actual']['matched'])
                self.assertFalse(swapped['responses'][-1]['actual'],incorrect)
                self.assertEqual(swapped['responses'][-1]['error'],'Observation timeout: visible')
                self.assertEqual(swapped['console_errors'],[])


if __name__ == '__main__':
    unittest.main()
