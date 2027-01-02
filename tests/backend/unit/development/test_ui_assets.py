"""Asset transport limits and application-only exposure, independent of a model answer."""
import unittest
from unittest.mock import patch
import os
import threading
import tempfile
import urllib.request
import urllib.error
from pathlib import Path
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from dev_agent.platform.shared import artifacts
from dev_agent.engines.development.generation import code_model
from dev_agent.engines.development.generation.static_host import Handler, static_test_server
from dev_agent.platform.models import model


class AssetTests(unittest.TestCase):
    def test_static_test_contract_catches_wrong_host_and_phantom_requests(self):
        from dev_agent.engines.development.generation.code_model import static_test_issue
        files = {"static/index.html": "<h1>Page</h1>", "static/main.js": "init()"}
        for test in ("server = HTTPServer(addr, SimpleHTTPRequestHandler)",
                     'urllib.request.urlopen(base_url + "/static/absent.css")'):
            self.assertTrue(static_test_issue(dict(files, **{"test_app.py": test})))
        for url in ("/", "/main.js?v=2", "/static/main.js"):
            self.assertFalse(static_test_issue(dict(files, **{"test_app.py": f"urlopen(base + {url!r})"})))

    def test_static_test_checks_html_roles_not_attribute_order_or_caption_as_type(self):
        html = '<button class="primary" type="submit">전송</button>'
        def issue(test):
            return code_model.static_test_issue({"static/index.html": html, "test_app.py": test})
        self.assertTrue(issue("""self.assertIn('<button type="submit">', content)"""))
        self.assertTrue(issue("""if tag == "button" and any(a[1] == "전송" for a in attrs if a[0] == "type"): pass"""))
        self.assertTrue(issue("""if tag == "button" and attrs.get("type") == "전송": pass"""))
        self.assertIsNone(issue("""if tag == "button" and attrs.get("type") == "submit": pass"""))
        self.assertIsNone(issue("""if tag == "button" and attrs.get("aria-label") == "전송": pass"""))
        self.assertIsNone(issue("""self.assertIn('전송', content)"""))

    def test_static_harness_is_checked_before_freeze_and_cannot_edit_app(self):
        response = {
            "implementation": {"runtime": "python-3.12-stdlib", "interface": "browser-static",
                               "reason": "Local form", "storage": "none"},
            "files": {"static/index.html": ["<button>Send</button>"], "README.md": ["Local"],
                      "test_app.py": ["HTTPServer(addr, handler)"]}, "static_assets": []}
        doc = {"content": {"requirements": [{"scenarios": [{"steps": ["‘Send’ 버튼을 누른다."]}]}]}}
        fixed = {"test_app.py": ["from app import static_test_server", "from urllib.request import urlopen",
                                 "import unittest", "class TestSite(unittest.TestCase):",
                                 "    def test_page(self):", "        with static_test_server() as base:",
                                 '            self.assertEqual(urlopen(base + "/", timeout=2).status, 200)']}
        with patch.object(code_model, "request_json", side_effect=[response, fixed]) as request:
            files, _ = code_model.generate_artifact(doc)
            self.assertIn('"button": ["Send"]', request.call_args_list[0].args[0])
            self.assertIn("static_test_server", files["test_app.py"])
            self.assertEqual(files["static/index.html"].strip(), "<button>Send</button>")
        with patch.object(code_model, "request_json", side_effect=[response, {"test_app.py": ["pass"]}]):
            with self.assertRaises(model.ModelError):
                code_model.generate_artifact(doc)

    def test_static_script_references_resolve_from_the_served_urls(self):
        files = {
            'static/index.html': '''<!-- <script src="comment.js"></script> -->
<script type="module" src="js/converter.js?v=2#module"></script>
<script src="/static/js/converter.js"></script>
<script src="/js/%63onverter.js"></script>
<script src="https://example.invalid/external.js"></script>
<script>const ready = true;</script>''',
            'static/help/guide.html': '''<base href="../js/">
<script src="converter.js"></script>''',
            'static/js/converter.js': 'export const ready = true;',
        }
        self.assertEqual(artifacts.missing_local_scripts(files), [])
        del files['static/js/converter.js']
        self.assertCountEqual(artifacts.missing_local_scripts(files), [
            ('static/index.html', 2, 'js/converter.js?v=2#module', 'static/js/converter.js'),
            ('static/index.html', 3, '/static/js/converter.js', 'static/js/converter.js'),
            ('static/index.html', 4, '/js/%63onverter.js', 'static/js/converter.js'),
            ('static/help/guide.html', 2, 'converter.js', 'static/js/converter.js'),
        ])

    def test_generation_declares_static_host_ownership_and_rejects_duplicate(self):
        document = {'content': {'purpose': 'Convert a temperature in the browser without storage'}}
        response = {
            'implementation': {'runtime': 'python-3.12-stdlib', 'interface': 'browser-static',
                               'reason': 'Browser-only calculation', 'storage': 'none'},
            'files': {
                'test_app.py': ['from app import static_test_server'],
                'README.md': ['Browser temperature converter'],
                'static/index.html': ['<input type="number" aria-label="Celsius">'],
            },
            'static_assets': [
                {'path': 'static/scripts/convert.js', 'lines': ['const fahrenheit = celsius => celsius * 1.8 + 32;']},
                {'path': 'static/styles/main.css', 'lines': ['input { max-width: 10em; }']},
            ],
        }
        duplicate = {**response, 'files': {**response['files'], 'app.py': ['raise RuntimeError()']}}
        for context in (None, {'official_documents': []}):
            with self.subTest(official_api_context=context), patch.object(code_model, 'request_json') as client:
                client.side_effect = [response, duplicate]
                files, _ = code_model.generate_artifact(document, official_api_context=context)
                prompt = client.call_args.args[0]
                self.assertIn('browser-static | python-3.12-stdlib | test_app.py, README.md, static/index.html | app.py', prompt)
                self.assertIn('http-api | python-3.12-stdlib | app.py, test_app.py, README.md | 없음', prompt)
                self.assertEqual(files['app.py'], code_model.static_host_source())
                schema = client.call_args.kwargs['schema']
                by_interface = {
                    (props['interface']['const'], props['runtime']['const']): variant['properties']
                    for variant in schema['anyOf'] if 'implementation' in variant['properties']
                    for props in [variant['properties']['implementation']['properties']]
                }
                static = by_interface['browser-static', 'python-3.12-stdlib']
                self.assertFalse(static['files']['additionalProperties'])
                self.assertNotIn('app.py', static['files']['properties'])
                for interface in ('browser-ui', 'http-api'):
                    self.assertIn('app.py', by_interface[interface, 'python-3.12-stdlib']['files']['required'])
                self.assertEqual(files['static/scripts/convert.js'], response['static_assets'][0]['lines'][0] + '\n')
                self.assertEqual(set(files), set(response['files']) | {'app.py', 'static/scripts/convert.js',
                                                                      'static/styles/main.css'})
                with self.assertRaisesRegex(model.ModelError, 'invalid_generated_files'):
                    code_model.generate_artifact(document, official_api_context=context)

    def test_complete_only_missing_local_scripts_once_before_publication(self):
        response = {
            "implementation": {"runtime": "python-3.12-stdlib", "interface": "browser-static",
                               "reason": "Client only", "storage": "none"},
            "files": {"test_app.py": ["import unittest"], "README.md": ["Guide"],
                      "static/index.html": ['<script src="lib/form.js?a"></script>',
                                            '<script src="/static/lib/form.js"></script>']},
        }
        path = "static/lib/form.js"
        context = {"official_documents": []}
        with patch.object(code_model, "request_json", side_effect=[response, {path: ["init();"]}]) as client:
            files, impl = code_model.generate_artifact({}, official_api_context=context)
            self.assertEqual(files[path], "init();\n")
            self.assertEqual(files["test_app.py"], "import unittest\n")
            self.assertEqual(client.call_count, 2)
            self.assertEqual(client.call_args.kwargs["schema"]["required"], [path])
            self.assertFalse(client.call_args.kwargs["schema"]["additionalProperties"])
            self.assertNotIn("app.py", client.call_args.args[1]["files"])
            self.assertIn("official_documents", client.call_args.args[1])
        for answer in ({}, {path: [" "]}, {path: ["init();"], "test_app.py": ["pass"]}):
            with self.subTest(answer=answer), patch.object(code_model, "request_json",
                    side_effect=[response, answer]) as client:
                with self.assertRaises(model.ModelError):
                    code_model.generate_artifact({})
                self.assertEqual(client.call_count, 2)
        with patch.object(code_model, "request_json", return_value={
                "changes": {"static/index.html": ['<script src="missing.js"></script>']}}):
            with self.assertRaises(model.ModelError):
                code_model.repair_artifact({}, files, impl, [{"actual": "Broken UI"}])

    def test_invalid_script_targets_do_not_trigger_more_model_requests(self):
        for target in ("invalid path.js", "app.py", "module.txt"):
            response = {
                "implementation": {"runtime": "python-3.12-stdlib", "interface": "browser-static",
                                   "reason": "Local page", "storage": "none"},
                "files": {"test_app.py": ["import unittest"], "README.md": ["Guide"],
                          "static/index.html": [f'<script src="{target}"></script>']},
            }
            with self.subTest(target=target), patch.object(code_model, "request_json", return_value=response) as client:
                with self.assertRaisesRegex(model.ModelError, "invalid_generated_files"):
                    code_model.generate_artifact({})
                client.assert_called_once()

    def test_static_generation_writes_html_before_tests_and_requires_asset_inventory(self):
        variant = code_model.artifact_schema(interface="browser-static")["anyOf"][0]
        order = list(variant["properties"]["files"]["properties"])
        self.assertLess(order.index("static/index.html"), order.index("test_app.py"))
        self.assertIn("static_assets", variant["required"])

    def test_generation_rejects_assets_that_are_invalid_or_collide_with_files(self):
        response = {
            'implementation': {'runtime': 'python-3.12-stdlib', 'interface': 'browser-static',
                               'reason': 'Browser-only calculation'},
            'files': {'test_app.py': ['import unittest'], 'README.md': ['Run the application'],
                      'static/index.html': ['<h1>Calculator</h1>']},
        }
        for paths in (['app.py'], ['static/index.html'], ['static/../main.js'],
                      ['static/main.js', 'static/main.js']):
            with self.subTest(paths=paths), self.assertRaisesRegex(model.ModelError, 'invalid_generated_files'):
                code_model.validate_artifact({
                    **response, 'static_assets': [{'path': path, 'lines': ['source']} for path in paths],
                })

    def test_new_browser_generation_requires_explicit_storage_choice(self):
        files = self.files()
        files.pop('app.py')
        choice = {'runtime': 'python-3.12-stdlib', 'reason': 'Browser state', 'interface': 'browser-static'}
        document = {'content': {'purpose': 'Record device settings'}}
        with patch.object(code_model, 'request_json') as client:
            for selection in ({}, {'storage': 'sessionStorage'}):
                client.return_value = {'files': files, 'implementation': {**choice, **selection}}
                with self.assertRaisesRegex(model.ModelError, 'invalid_browser_storage_declaration'):
                    code_model.generate_artifact(document)
            for storage, saved in (('none', choice), ('localStorage', {**choice, 'storage': 'localStorage'})):
                client.return_value = {'files': files, 'implementation': {**choice, 'storage': storage}}
                _, implementation = code_model.generate_artifact(document)
                self.assertEqual(implementation, saved)
        schema = code_model.artifact_schema()['anyOf']
        for variant in schema:
            implementation = variant['properties'].get('implementation')
            if implementation is None:
                continue
            properties = implementation['properties']
            if properties['interface']['const'] == 'http-api':
                self.assertNotIn('storage', properties)
            else:
                self.assertIn('storage', implementation['required'])
                self.assertCountEqual(properties['storage']['enum'], ('none', 'localStorage'))

    def test_delta_repair_preserves_unmodified_files_and_runtime_and_protects_host(self):
        files=self.files();impl={'runtime':'python-3.12-stdlib','reason':'Existing choice'}
        with patch.object(code_model,'request_json',return_value={'changes':{'static/styles/main.css':['body{color:red}']}}):
            result,selected=code_model.repair_artifact({},files,impl,[{'actual':'CSS defect'}])
        self.assertEqual(selected,impl)
        for name in files:
            if name!='static/styles/main.css':self.assertEqual(result[name],files[name])
        self.assertEqual(files['static/styles/main.css'],'body{color:green}')
        impl={**impl,'interface':'browser-static'}
        with patch.object(code_model,'request_json',return_value={'changes':{'app.py':['changed host']}}):
            with self.assertRaises(model.ModelError):code_model.repair_artifact({},files,impl,[])

    def test_confirmed_ui_repair_replaces_only_the_original_line_ranges(self):
        files = self.files()
        implementation = {'runtime':'python-3.12-stdlib','reason':'Browser UI','interface':'browser-static'}
        path = 'static/styles/main.css'
        original = '/* Shipment status */\r\n.card { color: green; }\r\n.summary { color: green; }\r\n'
        files[path] = original
        report = {'scenario_id':'REQ-001:1','confirmed_observations':[{'step':2}],'reproduction_actions':[]}
        edit={'path':path,'start_line':3,'end_line':3,'lines':['.summary { color: blue; }']}
        other={**edit,'start_line':2,'end_line':2,'lines':['.card {','  color: green;','}']}
        reply={'diagnosis':'The summary uses the card color.','edits':[other,edit]}
        with patch.object(code_model,'request_json',return_value=reply) as client:
            result, selected = code_model.repair_artifact({},files,implementation,[report])
        self.assertEqual(result[path],'/* Shipment status */\r\n.card {\r\n  color: green;\r\n}\r\n.summary { color: blue; }\r\n')
        self.assertEqual(selected,implementation)
        self.assertEqual(files[path],original)
        self.assertEqual({name:text for name,text in result.items() if name not in (path,'app.py')},
                         {name:text for name,text in files.items() if name not in (path,'app.py')})
        schema = client.call_args.kwargs['schema']['anyOf'][0]['properties']['edits']['items']
        self.assertIn(path,schema['properties']['path']['enum'])
        self.assertNotIn('app.py',schema['properties']['path']['enum'])
        self.assertEqual(client.call_args.args[1]['files'][path].splitlines()[-1], '3\t.summary { color: green; }')
        for invalid in ({**edit,'start_line':0}, {**edit,'end_line':4}, {**edit,'lines':['.summary { color: green; }']},
                        {**edit,'lines':['first\nsecond']}, {**edit,'path':'app.py'}, {**edit,'path':'static/new.css'}):
            with patch.object(code_model,'request_json',return_value={**reply,'edits':[invalid]}):
                with self.assertRaisesRegex(model.ModelError,'invalid_generated_files'):
                    code_model.repair_artifact({},files,implementation,[report])
            self.assertEqual(files[path],original)
        with patch.object(code_model,'request_json',return_value={**reply,'edits':[edit,{**edit,'start_line':2}]}):
            with self.assertRaisesRegex(model.ModelError,'invalid_generated_files'):
                code_model.repair_artifact({},files,implementation,[report])
        self.assertEqual(files[path],original)

    def test_unchanged_model_files_do_not_update_an_existing_static_host(self):
        files = self.files()
        implementation = {'runtime': 'python-3.12-stdlib', 'reason': 'Browser UI',
                          'interface': 'browser-static'}
        path = 'static/styles/main.css'
        with patch.object(code_model, 'request_json', return_value={'changes': {path: files[path]}}):
            repaired, _ = code_model.repair_artifact({}, files, implementation, [])
        self.assertEqual(repaired, files)

    def test_static_interface_injects_only_the_generic_host(self):
        files=self.files();files.pop('app.py')
        impl={'runtime':'python-3.12-stdlib','reason':'Browser-only state','interface':'browser-static'}
        normalized,selected=code_model.validate_artifact({'files':files,'implementation':impl})
        self.assertEqual(normalized['app.py'],Path(code_model.__file__).with_name('static_host.py').read_text())
        self.assertEqual(selected,impl)
        self.assertEqual(normalized['static/index.html'],files['static/index.html'])

    def test_generic_host_maps_assets_and_rejects_other_paths(self):
        previous=os.getcwd()
        with tempfile.TemporaryDirectory() as folder:
            os.chdir(folder)
            Path('static/js').mkdir(parents=True)
            Path('static/index.html').write_text('<h1>Static host</h1>')
            Path('static/js/main.js').write_text('export const ready=true;')
            Path('private.py').write_text('private source')
            server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            base=f'http://127.0.0.1:{server.server_address[1]}'
            try:
                with urllib.request.urlopen(base+'/') as response:
                    self.assertEqual(response.read(),b'<h1>Static host</h1>')
                    self.assertTrue(response.headers['Content-Type'].startswith('text/html'))
                with urllib.request.urlopen(base+'/static/js/main.js') as response:
                    self.assertEqual(response.read(),b'export const ready=true;')
                    self.assertTrue(response.headers['Content-Type'].startswith('text/javascript'))
                with urllib.request.urlopen(base+'/js/main.js') as response:
                    self.assertEqual(response.read(),b'export const ready=true;')
                with urllib.request.urlopen(urllib.request.Request(base+'/',method='HEAD')) as response:
                    self.assertEqual(response.read(),b'')
                for path in ('/private.py','/static/../private.py','/static/%2e%2e/private.py','/static/%00.js','/missing'):
                    with self.assertRaises(urllib.error.HTTPError) as caught:urllib.request.urlopen(base+path)
                    self.assertEqual(caught.exception.code,404)
            finally:
                server.shutdown();server.server_close();thread.join();os.chdir(previous)

    def test_static_app_test_server_serves_the_entry_instead_of_the_work_directory(self):
        previous = os.getcwd()
        with tempfile.TemporaryDirectory() as folder:
            os.chdir(folder)
            try:
                Path('static').mkdir()
                entry = Path('static/index.html')
                entry.write_text('<h1>Device settings</h1>')

                def check_entry(base_url):
                    with urllib.request.urlopen(base_url + '/', timeout=2) as response:
                        self.assertEqual(response.headers.get_content_type(), 'text/html')
                        self.assertEqual(response.read(), entry.read_bytes())

                with static_test_server() as base_url:
                    check_entry(base_url)
                with ThreadingHTTPServer(('127.0.0.1', 0), SimpleHTTPRequestHandler) as wrong_server:
                    thread = threading.Thread(target=wrong_server.serve_forever)
                    thread.start()
                    try:
                        with self.assertRaises(AssertionError):
                            check_entry(f'http://127.0.0.1:{wrong_server.server_port}')
                    finally:
                        wrong_server.shutdown()
                        thread.join()
            finally:
                os.chdir(previous)

    def test_source_line_transport_preserves_whitespace_and_legacy_text(self):
        lines=['def value():','    return "한글"','','# end']
        self.assertEqual(code_model.source_text(lines),'def value():\n    return "한글"\n\n# end\n')
        self.assertEqual(code_model.source_text('const a=1;\n'),'const a=1;\n')
        for bad in ([],[1],['a\nb'],None):
            with self.assertRaises(ValueError):code_model.source_text(bad)
        files=self.files()
        normalized,_=code_model.validate_artifact({'files':{key:value.splitlines() for key,value in files.items()}})
        self.assertEqual(set(normalized),set(files))

    def test_ui_choice_requires_an_entry_and_unknown_interface_is_rejected(self):
        files=self.files();impl={'runtime':'python-3.12-stdlib','reason':'UI','interface':'browser-ui'}
        artifacts.validate(files,impl)
        del files['static/index.html']
        with self.assertRaises(ValueError):artifacts.validate(files,impl)
        with self.assertRaises(ValueError):artifacts.validate(self.files(),{**impl,'interface':'unknown'})
    def test_repairs_preserve_original_test_bytes(self):
        impl = dict(runtime="python-3.12-stdlib", reason="Existing choice")
        files = dict(self.files(), **{"test_app.py": "assert status == 404\n"})
        with patch.object(code_model, "request_json", return_value={"changes": {
                "test_app.py": ["assert status == 200"], "app.py": ["status = 404"]}}):
            fixed, _ = code_model.repair_artifact({}, files, impl, [])
        self.assertEqual(fixed["test_app.py"], "assert status == 404\n")
        self.assertEqual(fixed["app.py"], "status = 404\n")

    def test_test_only_edits_and_node_test_replacements_cannot_be_saved(self):
        edit = dict(path="test_app.py", start_line=1, end_line=1, lines=["assert True"])
        with patch.object(code_model, "request_json", return_value={"diagnosis": "test", "edits": [edit]}):
            with self.assertRaises(model.ModelError):
                code_model.repair_artifact({}, self.files(), {}, [{"confirmed_observations": [1], "reproduction_actions": []}])
        node = {"app.mjs": "export {};", "README.md": "run", "test_app.mjs": "assert.ok(false);"}
        with patch.object(code_model, "request_json", return_value={"changes": {"test_app.mjs": ["pass"]}}):
            with self.assertRaises(model.ModelError):
                code_model.repair_artifact({}, node, dict(runtime="node-22-stdlib", reason="API"), [])

    def files(self):
        return {'app.py':'pass','test_app.py':'pass','README.md':'guide',
                'static/index.html':'<h1>Screen</h1>','static/js/module.js':'export const value=1;',
                'static/styles/main.css':'body{color:green}'}

    def test_legacy_and_nested_assets_for_both_runtimes(self):
        files=self.files()
        self.assertEqual(artifacts.validate(files,None),'python-3.12-stdlib')
        node={key:value for key,value in files.items() if key not in ('app.py','test_app.py')}
        node.update({'app.mjs':'export {};','test_app.mjs':'export {};'})
        self.assertEqual(artifacts.validate(node,{'runtime':'node-22-stdlib','reason':'JS'}),'node-22-stdlib')
        self.assertEqual(artifacts.validate({key:value for key,value in files.items() if not key.startswith('static/')},None),'python-3.12-stdlib')

    def test_invalid_and_ambiguous_paths_are_rejected(self):
        for path in ('../escape.js','/static/a.js','static/../app.py','static//a.js','static/./a.js',
                     'static/.env.js','static/a\\b.js','static/%2e%2e/a.js','static/app.py',
                     'static/app.svg','static/a.js?query','static/a\n.js',2):
            with self.subTest(path=path),self.assertRaises(ValueError):
                artifacts.validate({**self.files(),path:'bad'},None)
        with self.assertRaises(ValueError):
            artifacts.validate({**self.files(),'static/js/module.js/child.css':'bad'},None)

    def test_count_per_file_and_total_utf8_limits(self):
        for files in ({**self.files(),**{f'static/{i}.js':'x' for i in range(21)}},
                      {**self.files(),'static/large.js':'a'*50001},
                      {**self.files(),**{f'static/{i}.js':'가'*50000 for i in range(4)}},
                      {**self.files(),'static/blank.css':' '}):
            with self.assertRaises(ValueError):artifacts.validate(files,None)

    def test_application_excludes_tests_and_private_metadata(self):
        files=self.files()
        self.assertEqual(set(artifacts.application_files(files,'python-3.12-stdlib')),
                         {'app.py','static/index.html','static/js/module.js','static/styles/main.css'})


if __name__=='__main__':unittest.main()


class StabilityTests(unittest.TestCase):
    def test_title_is_data(self):
        source = "def handle_starttag(self, tag, attrs):\n if tag == 'title' and dict(attrs).get('text'): pass"
        assert "handle_data" in code_model.static_test_issue({"test_app.py": source})
        assert not code_model.static_test_issue({"test_app.py": source.replace("'text'", "'lang'")})
