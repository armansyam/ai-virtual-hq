"""Akun Admin: tanggal ganti kata sandi, sesi lama gugur setelah ganti, batas percobaan, panjang minimal.
Jalankan: python3 -m unittest discover -s tests"""
import base64
import hashlib
import hmac
import http.client
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
if not os.environ.get("APP_DATA_DIR"):
    os.environ["APP_DATA_DIR"] = tempfile.mkdtemp(prefix="hq-test-acct-")
import server  # noqa: E402

PW_OLD = "KataSandiLama-12345"
PW_NEW = "KataSandiBaru-67890"


class AccountBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="hq-acct-")
        self.auth_file = os.path.join(self.tmp, "admin_auth.json")
        self._patches = [
            mock.patch.object(server, "ADMIN_AUTH_FILE", self.auth_file),
            mock.patch.dict(os.environ, {"ADMIN_USERNAME": "", "ADMIN_PASSWORD": "", "ADMIN_PASSWORD_HASH": ""}),
        ]
        for p in self._patches:
            p.start()
        server._LOGIN_ATTEMPTS.clear()

    def tearDown(self):
        for p in self._patches:
            p.stop()
        server._LOGIN_ATTEMPTS.clear()

    def read_file(self):
        with open(self.auth_file, encoding="utf-8") as f:
            return json.load(f)


class SavedTimestamps(AccountBase):
    def test_new_password_records_change_date(self):
        server._save_admin_credentials("ceo", PW_OLD)
        d = self.read_file()
        self.assertTrue(d.get("passwordChangedAt"))
        self.assertEqual(d["passwordChangedAt"], d["updatedAt"])

    def test_username_only_change_keeps_password_date(self):
        server._save_admin_credentials("ceo", PW_OLD)
        first = self.read_file()["passwordChangedAt"]
        with open(self.auth_file, encoding="utf-8") as f:
            raw = json.load(f)
        raw["passwordChangedAt"] = "2026-01-02 03:04:05"
        with open(self.auth_file, "w", encoding="utf-8") as f:
            json.dump(raw, f)
        server._save_admin_credentials("bos", existing_hash=raw["passwordHash"])
        d = self.read_file()
        self.assertEqual(d["username"], "bos")
        self.assertEqual(d["passwordChangedAt"], "2026-01-02 03:04:05")
        self.assertNotEqual(first, "2026-01-02 03:04:05")

    def test_info_reports_age_and_source(self):
        server._save_admin_credentials("ceo", PW_OLD)
        info = server._admin_account_info()
        self.assertEqual(info["username"], "ceo")
        self.assertEqual(info["source"], "file")
        self.assertEqual(info["passwordAgeDays"], 0)
        self.assertTrue(info["passwordChangedAt"])

    def test_old_file_without_password_date_falls_back_to_updated_at(self):
        h = server._hash_password(PW_OLD)
        with open(self.auth_file, "w", encoding="utf-8") as f:
            json.dump({"username": "ceo", "passwordHash": h, "updatedAt": "2020-01-02 03:04:05"}, f)
        info = server._admin_account_info()
        self.assertIsNone(info["passwordChangedAt"])
        self.assertEqual(info["updatedAt"], "2020-01-02 03:04:05")
        self.assertGreater(info["updatedAgeDays"], 0)

    def test_info_without_account(self):
        self.assertIsNone(server._admin_account_info())


class SessionsDieAfterPasswordChange(AccountBase):
    def _legacy_token(self, username):
        payload = {"u": username, "exp": int(time.time()) + 3600}
        b64 = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode().rstrip("=")
        sig = hmac.new(server._get_session_secret().encode(), b64.encode("ascii"), hashlib.sha256).hexdigest()
        return f"{b64}.{sig}"

    def test_token_valid_until_password_changes(self):
        server._save_admin_credentials("ceo", PW_OLD)
        tok = server._create_session_token("ceo")
        self.assertEqual(server._verify_session_token(tok), "ceo")
        server._save_admin_credentials("ceo", PW_NEW)
        self.assertIsNone(server._verify_session_token(tok))
        self.assertEqual(server._verify_session_token(server._create_session_token("ceo")), "ceo")

    def test_token_without_version_rejected_when_account_exists(self):
        server._save_admin_credentials("ceo", PW_OLD)
        self.assertIsNone(server._verify_session_token(self._legacy_token("ceo")))

    def test_username_only_change_also_ends_old_sessions(self):
        server._save_admin_credentials("ceo", PW_OLD)
        tok = server._create_session_token("ceo")
        server._save_admin_credentials("bos", existing_hash=self.read_file()["passwordHash"])
        self.assertIsNone(server._verify_session_token(tok))


class AccountOverHttp(AccountBase):
    @classmethod
    def setUpClass(cls):
        # create_hq_server menyimpan status jam kantor (malam = tutup) ke data uji bersama dan membuat tes lain
        # (OfficePausedError) gagal bila tes ini jalan lebih dulu. Netralkan selama kelas ini.
        cls._office_patch = mock.patch.object(server, "sync_office_schedule_state", lambda *a, **k: None)
        cls._office_patch.start()
        cls.httpd = server.create_hq_server(host="127.0.0.1", port=0, start_heartbeat=False)
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls._office_patch.stop()

    def call(self, method, path, body=None, token=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        headers = {}
        if token:
            headers["Cookie"] = f"{server.SESSION_COOKIE_NAME}={token}"
        raw = None
        if body is not None:
            raw = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        c.request(method, path, body=raw, headers=headers)
        r = c.getresponse()
        data = r.read()
        c.close()
        try:
            return r.status, json.loads(data)
        except Exception:
            return r.status, {}

    def test_account_info_requires_login_and_has_no_hash(self):
        server._save_admin_credentials("ceo", PW_OLD)
        self.assertEqual(self.call("GET", "/api/auth/account")[0], 401)
        st, js = self.call("GET", "/api/auth/account", token=server._create_session_token("ceo"))
        self.assertEqual(st, 200)
        self.assertTrue(js["hasAccount"])
        self.assertEqual(js["username"], "ceo")
        self.assertEqual(js["minPasswordLength"], 12)
        self.assertNotIn("passwordHash", json.dumps(js))
        self.assertNotIn("pbkdf2", json.dumps(js))

    def test_change_password_end_to_end(self):
        server._save_admin_credentials("ceo", PW_OLD)
        old_tok = server._create_session_token("ceo")
        st, js = self.call("POST", "/api/auth/credentials",
                           {"currentPassword": PW_OLD, "newUsername": "ceo", "newPassword": PW_NEW}, old_tok)
        self.assertEqual(st, 200, js)
        new_tok = js["sessionToken"]
        self.assertEqual(self.call("GET", "/api/auth/account", token=old_tok)[0], 401)
        st, info = self.call("GET", "/api/auth/account", token=new_tok)
        self.assertEqual(st, 200)
        self.assertEqual(info["passwordAgeDays"], 0)
        self.assertTrue(info["passwordChangedAt"])
        self.assertTrue(server._verify_password(PW_NEW, self.read_file()["passwordHash"]))

    def test_rejects_wrong_current_and_short_new_password(self):
        server._save_admin_credentials("ceo", PW_OLD)
        tok = server._create_session_token("ceo")
        st, _ = self.call("POST", "/api/auth/credentials", {"currentPassword": "salah", "newPassword": PW_NEW}, tok)
        self.assertEqual(st, 401)
        st, js = self.call("POST", "/api/auth/credentials", {"currentPassword": PW_OLD, "newPassword": "pendek123"}, tok)
        self.assertEqual(st, 400)
        self.assertIn("12", js["error"])
        self.assertTrue(server._verify_password(PW_OLD, self.read_file()["passwordHash"]))

    def test_wrong_current_password_is_rate_limited(self):
        server._save_admin_credentials("ceo", PW_OLD)
        tok = server._create_session_token("ceo")
        codes = [self.call("POST", "/api/auth/credentials", {"currentPassword": "x%d" % i, "newPassword": PW_NEW}, tok)[0]
                 for i in range(10)]
        self.assertEqual(codes[:8], [401] * 8)
        self.assertEqual(codes[8], 429)
        st, _ = self.call("POST", "/api/auth/credentials", {"currentPassword": PW_OLD, "newPassword": PW_NEW}, tok)
        self.assertEqual(st, 429)


if __name__ == "__main__":
    unittest.main()
