"""Regresi: /brand/%2e%2e/.env membaca rahasia tanpa login (awalan diperiksa pada path mentah, lalu didekode & dinormalkan)."""
import http.client
import os
import sys
import tempfile
import threading
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
if not os.environ.get("APP_DATA_DIR"):
    os.environ["APP_DATA_DIR"] = tempfile.mkdtemp(prefix="hq-test-static-")
import server  # noqa: E402


class StaticTargetAllowed(unittest.TestCase):
    def ok(self, p):
        return server._static_target_allowed(p, ROOT)

    def test_legit_files_allowed(self):
        self.assertTrue(self.ok("/three.min.js"))
        self.assertTrue(self.ok("/index.html"))
        self.assertTrue(self.ok("/brand/logo.png"))
        self.assertTrue(self.ok("/uploads/a/b.png"))

    def test_traversal_variants_rejected(self):
        for p in (
            "/brand/%2e%2e/.env",
            "/brand/%2E%2E/.env",
            "/brand/%2e%2e/config/admin_auth.json",
            "/brand/..%2f.env",
            "/brand/../.env",
            "/brand/%2e%2e%2fserver.py",
            "/uploads/%2e%2e/server.py",
            "/reports/%2e%2e/%2e%2e/etc/passwd",
            "/brand/%00/.env",
            "/brand/..%5c.env",
            "/brand/./../.env",
        ):
            self.assertFalse(self.ok(p), p)

    def test_other_roots_and_dirs_rejected(self):
        for p in ("/.env", "/server.py", "/config/admin_auth.json", "/brand", "/brand/", "/memory/x.md", "/"):
            self.assertFalse(self.ok(p), p)


class StaticOverHttp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = server.create_hq_server(host="127.0.0.1", port=0, start_heartbeat=False)
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def get(self, path, cookie=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        # putrequest mengirim path apa adanya (tanpa menormalkan %2e%2e di sisi klien)
        c.putrequest("GET", path, skip_host=False)
        if cookie:
            c.putheader("Cookie", cookie)
        c.endheaders()
        r = c.getresponse()
        body = r.read()
        c.close()
        return r.status, body

    def test_public_traversal_blocked_and_no_secret_leak(self):
        marker = b"SESSION_SECRET"
        for p in ("/brand/%2e%2e/server.py", "/brand/%2e%2e/.env", "/brand/%2e%2e/config/admin_auth.json"):
            status, body = self.get(p)
            self.assertEqual(status, 403, p)
            self.assertNotIn(marker, body)
            self.assertNotIn(b"def _verify_session_token", body)

    def test_authenticated_traversal_also_blocked(self):
        tok = server._create_session_token("ceo")
        cookie = f"{server.SESSION_COOKIE_NAME}={tok}"
        for p in ("/uploads/%2e%2e/server.py", "/reports/%2e%2e/.env", "/daily-content/%2e%2e/server.py"):
            status, body = self.get(p, cookie)
            self.assertEqual(status, 403, p)
            self.assertNotIn(b"def _verify_session_token", body)

    def test_head_does_not_reveal_private_files(self):
        def head(path):
            c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
            c.request("HEAD", path)
            r = c.getresponse()
            r.read()
            c.close()
            return r.status, r.headers.get("Content-Length"), r.headers.get("Last-Modified")

        for p in ("/server.py", "/.env", "/config/admin_auth.json", "/brand/%2e%2e/server.py", "/tidak-ada"):
            self.assertEqual(head(p), (403, "0", None), p)
        self.assertEqual(head("/")[0], 200)
        self.assertEqual(head("/three.min.js")[0], 200)

    def test_legit_static_still_served(self):
        status, body = self.get("/three.min.js")
        self.assertEqual(status, 200)
        self.assertGreater(len(body), 1000)


if __name__ == "__main__":
    unittest.main()
