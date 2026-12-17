"""The testing environment only adopts a server that really is a model."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from scripts import demo


def serve(body: bytes):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


def test_another_web_app_on_the_port_is_not_mistaken_for_the_model():
    for body, expected in ((b"<!doctype html><title>some app</title>", False), (b'["not", "a", "model"]', False),
                           (json.dumps({"data": [{"id": "legal-ai-model"}]}).encode(), True)):
        server, url = serve(body)
        try:
            assert demo.model_ok(url) is expected, body
        finally:
            server.shutdown()
            server.server_close()
