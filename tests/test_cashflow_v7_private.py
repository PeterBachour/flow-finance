"""Private viewer transport tests, only synthetic HTML on ephemeral loopback."""
import http.client
from threading import Thread
import unittest

from maintenance.private_view_v7 import _LocalServer


class PrivateViewTests(unittest.TestCase):
    def setUp(self):
        self.server = _LocalServer("SYNTHETIC-VIEW", port=0)
        self.addCleanup(self.server.server_close)
        self.thread = Thread(target=self.server.serve_forever, args=(.01,), daemon=True)
        self.thread.start()
        self.addCleanup(self.thread.join, 2)
        self.addCleanup(self.server.shutdown)

    def request(self, method="POST", code=None, origin=None, host=None):
        conn = http.client.HTTPConnection(*self.server.server_address, timeout=2)
        try:
            headers = {"Host": host or self.server.address, "Origin": origin or "http://" + self.server.address,
                       "Content-Type": "application/x-www-form-urlencoded"}
            conn.request(method, "/", "code=" + (code or self.server.code), headers)
            reply = conn.getresponse()
            self.assertEqual(reply.getheader("Cache-Control"), "no-store")
            return reply.status, reply.read()
        finally:
            conn.close()

    def test_loopback_only_and_single_use(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")
        self.assertNotIn(b"SYNTHETIC-VIEW", self.request("GET")[1])
        self.assertEqual(self.request(origin="https://invalid.example")[0], 403)
        self.assertEqual(self.request(host="invalid.example")[0], 403)
        self.assertEqual(self.request(code="invalid")[0], 403)
        self.assertEqual(self.request(), (200, b"SYNTHETIC-VIEW"))
        self.assertEqual(self.request(), (403, "Accès refusé.".encode()))

    def test_expiry_and_attempts(self):
        self.server.deadline = 0
        self.assertEqual(self.request(), (403, "Accès refusé.".encode()))
        self.server.deadline = float("inf")
        self.server.attempts = 0
        self.assertEqual(self.request(), (403, "Accès refusé.".encode()))
