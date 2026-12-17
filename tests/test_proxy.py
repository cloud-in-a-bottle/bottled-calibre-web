"""Exercise the sidecar over HTTP without needing a running Bottle."""

from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from unittest import TestCase
from wsgiref.simple_server import make_server

from auth_proxy import AuthProxyHandler


class ProxyTest(TestCase):
    def start(self, server):
        self.addCleanup(server.server_close)
        thread = Thread(target=server.serve_forever, args=(0.01,))
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        return server.server_port

    def setUp(self):
        self.received = []

        def upstream(env, respond):
            body = env['wsgi.input'].read(int(env['CONTENT_LENGTH'] or 0))
            self.received.append((env.get('HTTP_X_OPENHOST_USER'), body, env.get('HTTP_X_PRIVATE')))
            respond('200 OK', [('Content-Length', '0')])
            return []

        class Handler(AuthProxyHandler):
            pass

        Handler.upstream_port = self.start(make_server('127.0.0.1', 0, upstream))
        self.port = self.start(ThreadingHTTPServer(('127.0.0.1', 0), Handler))

    def post(self, *headers):
        conn = HTTPConnection('127.0.0.1', self.port, timeout=3)
        try:
            conn.putrequest('POST', '/')
            for name, value in headers:
                conn.putheader(name, value)
            conn.endheaders(b'abc')
            with conn.getresponse() as response:
                response.read()
                return response.status
        finally:
            conn.close()

    def test_identity_and_upload(self):
        headers = [('Content-Length', '3'), ('X_OpenHost-User', 'other')]
        self.assertEqual(self.post(*headers), 200)
        self.assertEqual(self.post(*headers, ('X-OpenHost-Is-Owner', 'true')), 200)
        self.assertEqual(self.received, [(None, b'abc', None), ('admin', b'abc', None)])

    def test_invalid_framing_never_reaches_upstream(self):
        self.assertEqual(self.post(('Content-Length', '2'), ('Content-Length', '3')), 400)
        self.assertEqual(self.post(('Content-Length', '+3')), 400)
        self.assertEqual(self.post(('Transfer-Encoding', 'identity'), ('Transfer-Encoding', 'chunked')), 501)
        self.assertEqual(self.received, [])

    def test_connection_nominated_header_is_not_forwarded(self):
        self.assertEqual(self.post(('Content-Length', '3'), ('Connection', 'X-Private'), ('X-Private', 'secret')), 200)
        self.assertEqual(self.post(('Content-Length', '3'), ('Connection', 'X_Private'), ('X_Private', 'secret')), 200)
        self.assertEqual(self.post(('Content-Length', '3'), ('Connection', 'X-Private'), ('X_Private', 'secret')), 200)
        self.assertEqual(self.received, [(None, b'abc', None)] * 3)

    def test_short_download_is_gateway_error(self):
        class Truncated(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header('Content-Length', '9')
                self.end_headers()
                self.wfile.write(b'abc')

        # Replace the usual upstream for this request with one that lies
        # about the body length and closes after three bytes.
        class Handler(AuthProxyHandler):
            upstream_port = self.start(ThreadingHTTPServer(('127.0.0.1', 0), Truncated))

        proxy_port = self.start(ThreadingHTTPServer(('127.0.0.1', 0), Handler))
        conn = HTTPConnection('127.0.0.1', proxy_port, timeout=3)
        try:
            conn.request('GET', '/book.epub')
            with conn.getresponse() as response:
                self.assertEqual(response.status, 502)
        finally:
            conn.close()

    def test_connection_nominated_response_header_is_not_forwarded(self):
        class Upstream(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header('Content-Length', '0')
                self.send_header('Connection', 'X-Private')
                self.send_header('X_Private', 'secret')
                self.end_headers()

        class Handler(AuthProxyHandler):
            upstream_port = self.start(ThreadingHTTPServer(('127.0.0.1', 0), Upstream))

        proxy_port = self.start(ThreadingHTTPServer(('127.0.0.1', 0), Handler))
        conn = HTTPConnection('127.0.0.1', proxy_port, timeout=3)
        try:
            conn.request('GET', '/')
            with conn.getresponse() as response:
                self.assertEqual(response.status, 200)
                self.assertIsNone(response.getheader('X_Private'))
                self.assertIsNone(response.getheader('Connection'))
        finally:
            conn.close()

    def test_head_preserves_book_length_without_body(self):
        class Upstream(BaseHTTPRequestHandler):
            def do_HEAD(self):
                self.send_response(200)
                self.send_header('Content-Length', '9')
                self.end_headers()

        class Handler(AuthProxyHandler):
            upstream_port = self.start(ThreadingHTTPServer(('127.0.0.1', 0), Upstream))

        proxy_port = self.start(ThreadingHTTPServer(('127.0.0.1', 0), Handler))
        conn = HTTPConnection('127.0.0.1', proxy_port, timeout=3)
        try:
            conn.request('HEAD', '/book.epub')
            with conn.getresponse() as response:
                self.assertEqual(response.status, 200)
                self.assertEqual(response.getheader('Content-Length'), '9')
                self.assertEqual(response.read(), b'')
        finally:
            conn.close()
