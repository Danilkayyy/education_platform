import os
import subprocess
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class ProbeHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/health/ready/":
            self.server.probe_headers = (self.headers["Host"], self.headers["X-Forwarded-Proto"])
            self.send_response(self.server.login_status)
            if self.server.login_status == 302:
                self.send_header("Location", "/existing-site/")
        else:
            self.send_response(200)
        self.end_headers()

    def log_message(self, format, *args):
        pass


class DockerHealthcheckTests(unittest.TestCase):
    def run_probe(self, login_status):
        script = Path(__file__).resolve().parents[1] / "ops" / "docker" / "healthcheck.py"
        with ThreadingHTTPServer(("127.0.0.1", 0), ProbeHandler) as server:
            server.login_status = login_status
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                result = subprocess.run(
                    [sys.executable, str(script), str(server.server_port)],
                    env={**os.environ, "DJANGO_ALLOWED_HOSTS": "integration.example"},
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                return result, server.probe_headers
            finally:
                server.shutdown()
                worker.join(timeout=2)

    def test_probe_uses_forwarded_https_and_the_configured_host(self):
        result, headers = self.run_probe(200)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(headers, ("integration.example", "https"))

    def test_redirect_cannot_mark_the_original_process_ready(self):
        result, _ = self.run_probe(302)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("302", result.stderr)
