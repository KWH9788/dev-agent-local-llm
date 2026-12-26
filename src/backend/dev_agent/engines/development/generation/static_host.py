"""Standard-library host for generated browser-only assets; no application business logic."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import unquote, urlsplit


class Handler(BaseHTTPRequestHandler):
    def serve_asset(self):
        path=unquote(urlsplit(self.path).path)
        if any(ord(char)<32 for char in path):
            self.send_error(404)
            return
        relative='index.html' if path=='/' else path[len('/static/'):] if path.startswith('/static/') else path.lstrip('/')
        root=Path('static').resolve()
        candidate=(root/relative).resolve()
        types={'.html':'text/html; charset=utf-8','.css':'text/css; charset=utf-8',
               '.js':'text/javascript; charset=utf-8'}
        if (not relative or '\\' in relative or any(part in ('.','..') or part.startswith('.') for part in relative.split('/'))
                or not candidate.is_relative_to(root) or not candidate.is_file() or candidate.suffix not in types):
            self.send_error(404)
            return
        data=candidate.read_bytes()
        self.send_response(200)
        self.send_header('Content-Type',types[candidate.suffix])
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-store')
        self.end_headers()
        if self.command!='HEAD':self.wfile.write(data)

    do_GET=do_HEAD=serve_asset

    def log_message(self,*args):pass


def run_server():
    with ThreadingHTTPServer(('127.0.0.1',8080),Handler) as server:
        server.serve_forever()


@contextmanager
def static_test_server():
    """Serve the same routes as the application on an available loopback port."""
    with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server:
        thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True)
        thread.start()
        try:
            yield f'http://127.0.0.1:{server.server_port}'
        finally:
            server.shutdown()
            thread.join()


if __name__=='__main__':run_server()
