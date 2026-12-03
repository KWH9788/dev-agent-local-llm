"""Supported generated application formats and fixed execution commands."""

import re
from html.parser import HTMLParser
from pathlib import PurePosixPath
from urllib.parse import unquote, urljoin, urlsplit

RUNTIMES = {
    "python-3.12-stdlib": {
        "files": {"app.py", "test_app.py", "README.md"},
        "image": "python:3.12-slim-bookworm@sha256:34386ef0cb081344d7ec1c103ba398e6e9f64e9ab3a1509accc92a4e24a07258",
        "run_command": ["python", "app.py"],
        "test_command": ["python", "-m", "unittest", "test_app"],
    },
    "node-22-stdlib": {
        "files": {"app.mjs", "test_app.mjs", "README.md"},
        "image": "node:22-bookworm-slim@sha256:c3de60bf2f9dd0ac6370e6117950ff62d6e339527e7472301c9c78a017978392",
        "run_command": ["node", "app.mjs"],
        "test_command": ["node", "--test", "test_app.mjs"],
    },
}


def validate(files, implementation):
    runtime = "python-3.12-stdlib"
    if implementation is not None:
        if (not isinstance(implementation, dict) or set(implementation) not in (
                {"runtime", "reason"}, {"runtime", "reason", "interface"}, {"runtime", "reason", "interface", "storage"})
                or not isinstance(implementation["reason"], str)
                or not 1 <= len(implementation["reason"].strip()) <= 4000):
            raise ValueError("Invalid implementation decision")
        if 'interface' in implementation and implementation['interface'] not in ('browser-ui','browser-static','http-api'):
            raise ValueError('Unsupported application interface')
        if 'storage' in implementation and (implementation['storage'] != 'localStorage'
                or implementation['interface'] not in ('browser-static', 'browser-ui')):
            raise ValueError('Browser localStorage requires a browser application')
        runtime = implementation["runtime"]
    if not isinstance(runtime, str) or runtime not in RUNTIMES:
        raise ValueError("Unsupported runtime")
    if (not isinstance(files, dict) or not RUNTIMES[runtime]["files"].issubset(files)
            or len(files) > 23
            or any(not isinstance(value, str) or not value.strip() or len(value) > 50000
                   for value in files.values())
            or sum(len(value.encode('utf-8')) for value in files.values()) > 500000):
        raise ValueError("Invalid generated files")
    for name in set(files) - RUNTIMES[runtime]['files']:
        if not static_path(name):
            raise ValueError('Only HTML, CSS and JS files below static/ are supported')
        if any(str(parent) in files for parent in PurePosixPath(name).parents):
            raise ValueError('A generated file cannot also be a directory')
    if implementation and implementation.get('interface') in ('browser-ui','browser-static') and 'static/index.html' not in files:
        raise ValueError('A browser UI requires static/index.html')
    if implementation and implementation.get('interface')=='browser-static' and runtime!='python-3.12-stdlib':
        raise ValueError('The provided static host uses Python 3.12')
    return runtime


def static_path(name):
    if not isinstance(name,str) or len(name)>200:
        return False
    path=PurePosixPath(name)
    return (len(path.parts)>=2 and path.parts[0]=='static' and str(path)==name
            and path.suffix in ('.html','.css','.js')
            and all(re.fullmatch(r'[A-Za-z0-9_-][A-Za-z0-9_.-]*',part) and part not in ('.','..')
                    for part in path.parts[1:]))


def application_files(files, runtime):
    entry='app.py' if runtime=='python-3.12-stdlib' else 'app.mjs'
    return {name:value for name,value in files.items() if name==entry or static_path(name)}


class _ScriptReferences(HTMLParser):
    def __init__(self):
        super().__init__()
        self.base = None
        self.scripts = []
        self.template_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag == 'template':
            self.template_depth += 1
        if self.template_depth:
            return
        attributes = dict(reversed(attrs))
        if tag == 'base' and 'href' in attributes and self.base is None:
            self.base = attributes['href'] or ''
        src = attributes.get('src')
        if tag == 'script' and src and src.strip():
            self.scripts.append((self.getpos()[0], src))

    def handle_endtag(self, tag):
        if tag == 'template' and self.template_depth:
            self.template_depth -= 1


def missing_local_scripts(files):
    """Resolve HTML script sources using the fixed browser-static host routes."""
    missing = []
    for name, html in sorted(files.items()):
        if not static_path(name) or not name.endswith('.html'):
            continue
        parser = _ScriptReferences()
        parser.feed(html)
        parser.close()
        url = '/' if name == 'static/index.html' else '/' + name
        try:
            base = urljoin(url, parser.base or '')
        except ValueError:
            base = url
        for line, src in parser.scripts:
            try:
                target = urlsplit(urljoin(base, src.strip()))
            except ValueError:
                continue
            if target.scheme or target.netloc:
                continue
            path = unquote(target.path)
            relative = 'index.html' if path == '/' else path.removeprefix('/static/').lstrip('/')
            asset = 'static/' + relative
            if asset not in files:
                missing.append((name, line, src, asset))
    return missing
