"""Webhook Meta: DM masuk langsung diproses, tanpa membuka HQ ke permintaan palsu."""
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

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("APP_DATA_DIR", tempfile.mkdtemp(prefix="hq-hook-test-"))
import hq_social  # noqa: E402
import server  # noqa: E402

SECRET = "rahasia-app-uji"
PATH = "/api/meta/webhook"


class _Patch:
    def __init__(self, target, **kw):
        self.t, self.kw, self.old = target, kw, {}

    def __enter__(self):
        for k, v in self.kw.items():
            self.old[k] = getattr(self.t, k)
            setattr(self.t, k, v)

    def __exit__(self, *a):
        for k, v in self.old.items():
            setattr(self.t, k, v)


def message_event(**message):
    return {"object": "instagram", "entry": [{"id": "222", "messaging": [{"sender": {"id": "u9"}, "message": message or {"mid": "m1", "text": "halo"}}]}]}


def signed(body, secret=SECRET):
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


class Events(unittest.TestCase):
    def test_only_customer_messages_ring(self):
        self.assertTrue(hq_social.webhook_has_customer_message(message_event()))
        self.assertTrue(hq_social.webhook_has_customer_message({"object": "instagram", "entry": [{"changes": [{"field": "messages", "value": {}}]}]}))
        for payload in (message_event(mid="m2", is_echo=True), {"object": "page", "entry": [{"messaging": [{"read": {}}, {"delivery": {}}]}]},
                        {"object": "user", "entry": [{"messaging": [{"message": {}}]}]}, {}, [], "x"):
            self.assertFalse(hq_social.webhook_has_customer_message(payload), payload)

    def test_signature_uses_app_secret(self):
        with _Patch(hq_social, load_config=lambda: {"meta": {"appSecret": SECRET}}):
            self.assertTrue(hq_social.verify_webhook_signature(b"{}", signed(b"{}")))
            for bad in (signed(b"{}", "salah"), signed(b"{ }"), "", None, "sha256=", "sha256=é"):
                self.assertFalse(hq_social.verify_webhook_signature(b"{}", bad), bad)
        with _Patch(hq_social, load_config=lambda: {"meta": {}}):
            self.assertFalse(hq_social.verify_webhook_signature(b"{}", signed(b"{}", "")))


class Http(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.office_off = server.load_world_state().get("officeOff", False)  # menyalakan server menerapkan jam kantor
        cls.httpd = server.create_hq_server(host="127.0.0.1", port=0, start_heartbeat=False)
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        server.update_world_state({"officeOff": cls.office_off})

    def setUp(self):
        self.rung = []
        self.patches = [_Patch(server, load_dm_cs_config=lambda: {"webhookVerifyToken": "tok-123"}, ring_dm_webhook=lambda: self.rung.append(1)),
                        _Patch(hq_social, load_config=lambda: {"meta": {"appSecret": SECRET}})]
        for p in self.patches:
            p.__enter__()

    def tearDown(self):
        for p in reversed(self.patches):
            p.__exit__()

    def call(self, method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request(method, path, body=body, headers=headers or {})
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, data

    def test_meta_verification_without_login(self):
        query = "?hub.mode=subscribe&hub.verify_token=tok-123&hub.challenge=99887766"
        self.assertEqual(self.call("GET", PATH + query), (200, b"99887766"))
        for bad in (query.replace("tok-123", "tok-999"), "?hub.mode=subscribe&hub.challenge=1", "",
                    query.replace("99887766", "%3Cscript%3E")):
            self.assertEqual(self.call("GET", PATH + bad)[0], 403, bad)

    def test_only_signed_events_are_accepted(self):
        body = json.dumps(message_event()).encode()
        self.assertEqual(self.call("POST", PATH, body, {"X-Hub-Signature-256": signed(body, "salah")})[0], 403)
        self.assertEqual(self.call("POST", PATH, body)[0], 403)
        self.assertEqual(self.rung, [])
        self.assertEqual(self.call("POST", PATH, body, {"X-Hub-Signature-256": signed(body)})[0], 200)
        self.assertEqual(self.rung, [1])

    def test_oversized_event_is_refused(self):
        self.assertEqual(self.call("POST", PATH, b"x" * (server.META_WEBHOOK_MAX_BYTES + 1))[0], 413)


class BackupPolling(unittest.TestCase):
    """Selama webhook terbukti mengirim, pengecekan berkala jadi cadangan 30 menit; pesan terlewat mengembalikannya."""

    def run_poll(self, state, convos=()):
        tasks = []
        with _Patch(hq_social, dm_conversations=lambda platform, limit=15: [c for c in convos if platform == "instagram"]):
            with _Patch(server, load_dm_cs_config=lambda: state, save_dm_cs_config=lambda c: state.update(c), load_taskboard=lambda: tasks,
                        save_taskboard=lambda t: None, post_room_chat=lambda *a, **k: None,
                        _social_dm_ids=lambda: {"pageId": "111", "igUserId": "222"}):
                return server.poll_social_dms()

    def test_interval_follows_webhook_health(self):
        five_min_ago = time.time() - 300
        quiet = {"lastPoll": five_min_ago, "webhookLastEvent": time.time() - 3600}
        self.run_poll(quiet)
        self.assertEqual(quiet["lastPoll"], five_min_ago)
        no_hook = {"lastPoll": five_min_ago}
        self.run_poll(no_hook)
        self.assertGreater(no_hook["lastPoll"], five_min_ago)

    def test_message_the_webhook_missed_restores_fast_polling(self):
        sent = time.strftime("%Y-%m-%dT%H:%M:%S+0000", time.gmtime(time.time() - 600))
        convo = {"id": "c1", "platform": "instagram", "messages": [{"id": "m1", "from": {"id": "u9"}, "message": "halo", "created_time": sent}]}
        state = {"lastPoll": 0, "webhookLastEvent": time.time() - 3600}
        self.assertEqual(self.run_poll(state, [convo]), 1)
        self.assertEqual(state["webhookLastEvent"], 0)


if __name__ == "__main__":
    unittest.main()
