"""Exercise the sidecar over HTTP without needing a running Bottle."""

from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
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
            self.received.append((env.get('HTTP_X_OPENHOST_USER'), body))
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
        self.assertEqual(self.received, [(None, b'abc'), ('admin', b'abc')])

    def test_invalid_framing_never_reaches_upstream(self):
        self.assertEqual(self.post(('Content-Length', '2'), ('Content-Length', '3')), 400)
        self.assertEqual(self.post(('Content-Length', '+3')), 400)
        self.assertEqual(self.post(('Transfer-Encoding', 'identity'), ('Transfer-Encoding', 'chunked')), 501)
        self.assertEqual(self.received, [])
