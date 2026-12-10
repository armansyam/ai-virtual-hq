"""Tombol "Sambungkan dengan Facebook": login OAuth resmi Meta menggantikan tempel token dari Graph API Explorer."""
import os
import sys
import tempfile
import unittest
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
if not os.environ.get("APP_DATA_DIR"):
    os.environ["APP_DATA_DIR"] = tempfile.mkdtemp(prefix="hq-test-oauth-")
import hq_social  # noqa: E402
import server  # noqa: E402


class _Patch:
    def __init__(self, obj, **kw):
        self.obj, self.kw, self.old = obj, kw, {}

    def __enter__(self):
        for k, v in self.kw.items():
            self.old[k] = getattr(self.obj, k)
            setattr(self.obj, k, v)
        return self

    def __exit__(self, *a):
        for k, v in self.old.items():
            setattr(self.obj, k, v)


def _qs(url):
    return {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlparse(url).query).items()}


class DialogUrl(unittest.TestCase):
    def test_config_id_replaces_scope(self):
        url = hq_social.oauth_dialog_url("123", "https://hq.example/oauth/meta/callback", "st4te", config_id="999")
        q = _qs(url)
        self.assertTrue(url.startswith("https://www.facebook.com/"))
        self.assertEqual(q["client_id"], "123")
        self.assertEqual(q["redirect_uri"], "https://hq.example/oauth/meta/callback")
        self.assertEqual(q["state"], "st4te")
        self.assertEqual(q["response_type"], "code")
        self.assertEqual(q["config_id"], "999")
        self.assertNotIn("scope", q)

    def test_scope_lists_needed_permissions_without_config(self):
        q = _qs(hq_social.oauth_dialog_url("123", "https://hq.example/cb", "s"))
        self.assertIn("instagram_manage_messages", q["scope"].split(","))
        self.assertNotIn("config_id", q)


class Start(unittest.TestCase):
    def setUp(self):
        server._meta_oauth_states.clear()
        self.cfg = {"meta": {"appId": "123", "appSecret": "sec"}}

    def _start(self, cfg=None, env="https://hq.example", ret="http://localhost:8484"):
        old = os.environ.get("HQ_PUBLIC_URL")
        os.environ["HQ_PUBLIC_URL"] = env
        try:
            with _Patch(hq_social, load_config=lambda: cfg if cfg is not None else self.cfg):
                return server.meta_oauth_start({"returnTo": ret})
        finally:
            if old is None:
                os.environ.pop("HQ_PUBLIC_URL", None)
            else:
                os.environ["HQ_PUBLIC_URL"] = old

    def test_start_gives_dialog_url_with_stored_state(self):
        res = self._start()
        self.assertTrue(res["ok"], res)
        q = _qs(res["url"])
        self.assertEqual(q["redirect_uri"], "https://hq.example/oauth/meta/callback")
        self.assertIn(q["state"], server._meta_oauth_states)

    def test_start_needs_public_address(self):
        res = self._start(env="")
        self.assertFalse(res["ok"])
        self.assertFalse(server._meta_oauth_states)

    def test_start_needs_app_id_and_secret(self):
        res = self._start(cfg={"meta": {}})
        self.assertFalse(res["ok"])
        self.assertIn("App ID", res["error"])

    def test_unsafe_return_address_is_dropped(self):
        res = self._start(ret="javascript:alert(1)")
        st = server._meta_oauth_states[_qs(res["url"])["state"]]
        self.assertEqual(st["returnTo"], "")


class Callback(unittest.TestCase):
    def setUp(self):
        server._meta_oauth_states.clear()
        self.cfg = {"meta": {"appId": "123", "appSecret": "sec"}}
        self.exchanged, self.connected, self.after = [], [], []
        os.environ["HQ_PUBLIC_URL"] = "https://hq.example"

    def tearDown(self):
        os.environ.pop("HQ_PUBLIC_URL", None)

    def _callback(self, query, connect_res=None):
        def exchange(app_id, secret, redirect_uri, code):
            self.exchanged.append((app_id, secret, redirect_uri, code))
            return "EAAsecretTOKEN"

        def connect(app_id, secret, token):
            self.connected.append((app_id, secret, token))
            return connect_res or {"ok": True, "message": "Tersambung ke Page Luxvite.id dan @luxvite.id."}

        def after(res):
            self.after.append(res)
            return res

        with _Patch(hq_social, load_config=lambda: self.cfg, oauth_exchange_code=exchange, meta_connect=connect), \
                _Patch(server, _after_meta_connect=after):
            return server.meta_oauth_callback(query)

    def _state(self, age=0, ret="http://localhost:8484"):
        st = "s" + str(len(server._meta_oauth_states))
        server._meta_oauth_states[st] = {"exp": server.time.time() + 600 - age, "returnTo": ret}
        return st

    def test_unknown_state_is_refused_without_exchange(self):
        status, page = self._callback({"state": "forged", "code": "abc"})
        self.assertEqual(status, 400)
        self.assertEqual(self.exchanged, [])

    def test_valid_state_connects_once(self):
        st = self._state()
        status, page = self._callback({"state": st, "code": "abc"})
        self.assertEqual(status, 200)
        self.assertEqual(self.exchanged, [("123", "sec", "https://hq.example/oauth/meta/callback", "abc")])
        self.assertEqual(self.connected, [("123", "sec", "EAAsecretTOKEN")])
        self.assertEqual(len(self.after), 1)
        self.assertNotIn("EAAsecretTOKEN", page)
        self.assertIn("Tersambung", page)
        self.assertIn("http://localhost:8484", page)
        status2, _ = self._callback({"state": st, "code": "abc"})
        self.assertEqual(status2, 400)
        self.assertEqual(len(self.exchanged), 1)

    def test_expired_state_is_refused(self):
        st = self._state(age=601)
        status, _ = self._callback({"state": st, "code": "abc"})
        self.assertEqual(status, 400)
        self.assertEqual(self.exchanged, [])

    def test_cancelled_login_consumes_state(self):
        st = self._state()
        status, page = self._callback({"state": st, "error": "access_denied", "error_reason": "user_denied"})
        self.assertEqual(status, 200)
        self.assertIn("dibatalkan", page)
        self.assertEqual(self.exchanged, [])
        self.assertNotIn(st, server._meta_oauth_states)

    def test_failed_connect_message_is_escaped(self):
        st = self._state()
        status, page = self._callback({"state": st, "code": "abc"}, connect_res={"ok": False, "error": "<b>Izin kurang</b>"})
        self.assertIn("&lt;b&gt;Izin kurang", page)
        self.assertNotIn("<b>Izin kurang", page)


class LogRedaction(unittest.TestCase):
    def test_login_code_and_state_are_hidden_from_access_log(self):
        line = '"GET /oauth/meta/callback?code=AQJ3secret&state=abc123 HTTP/1.1" 200 -'
        out = server._redact_log_line(line)
        self.assertNotIn("AQJ3secret", out)
        self.assertNotIn("abc123", out)
        self.assertIn("/oauth/meta/callback", out)

    def test_other_requests_are_logged_unchanged(self):
        line = '"GET /api/world-state?chatVersion=7544 HTTP/1.1" 200 -'
        self.assertEqual(server._redact_log_line(line), line)


if __name__ == "__main__":
    unittest.main()
