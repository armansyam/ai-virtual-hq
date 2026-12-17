"""Email perkenalan ke calon mitra: aturan anti-spam dan persetujuan hanya oleh CEO."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("APP_DATA_DIR", tempfile.mkdtemp(prefix="hq-outreach-test-"))
import hq_outreach  # noqa: E402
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

SPEC = {"to": "halo@weddingmitra.co.id", "name": "Mitra Wedding", "sourceUrl": "https://weddingmitra.co.id/kontak",
        "subject": "Kerja sama undangan digital untuk klien Anda",
        "body": "Halo Mitra Wedding,\n\nKami dari Luxvite menyediakan undangan digital. Program mitra kami memberi potongan harga langsung. "
                "Detailnya ada di https://luxvite.id/partner. Bila cocok, balas email ini.\n\nSalam"}


class OutreachRules(unittest.TestCase):
    def test_valid_proposal_passes(self):
        clean, err = hq_outreach.check_proposal(SPEC, {})
        self.assertEqual(err, "")
        self.assertEqual(clean["to"], "halo@weddingmitra.co.id")

    def test_bad_proposals_are_refused(self):
        sent = {"a": {"to": "halo@weddingmitra.co.id", "status": "TERKIRIM"}}
        for change, records in ((dict(to="bukan-email"), {}), (dict(to="noreply@x.com"), {}), (dict(to="cs@luxvite.id"), {}),
                                (dict(sourceUrl=""), {}), (dict(body="terlalu pendek"), {}), (dict(subject=""), {}),
                                (dict(body=SPEC["body"] + " https://situs-lain.com/x"), {}),
                                (dict(body=SPEC["body"] + " https://luxvite.id.penipu.com/x"), {}), ({}, sent)):
            clean, err = hq_outreach.check_proposal({**SPEC, **change}, records)
            self.assertIsNone(clean, change)
            self.assertTrue(err)

    def test_address_must_be_printed_on_the_source_page(self):
        self.assertTrue(hq_outreach.address_on_page("halo@weddingmitra.co.id", '<a href="mailto:Halo@WeddingMitra.co.id">surel</a>'))
        self.assertTrue(hq_outreach.address_on_page("halo@weddingmitra.co.id", "Email: halo&#64;weddingmitra.co.id"))
        self.assertFalse(hq_outreach.address_on_page("halo@weddingmitra.co.id", "Email: xhalo@weddingmitra.co.id atau halo@weddingmitra.co.idn"))


class OutreachNeedsCeo(unittest.TestCase):
    def _ready(self, sent):
        store, autopilot = {}, {"pendingApprovals": []}
        email_cfg = {"enabled": True, "gmailUser": "k@gmail.com", "appPassword": "x", "supportAddress": "support@luxvite.id"}
        hq = _Patch(server, load_outreach=lambda: store.setdefault("cfg", {"records": {}}), save_outreach=lambda c: store.update(cfg=c),
                    load_email_cs_config=lambda: email_cfg, load_autopilot_config=lambda: autopilot,
                    _save_autopilot_config_unlocked=lambda c: autopilot.update(c), _default_autopilot_config=lambda: dict(autopilot),
                    AUTOPILOT_CONFIG_FILE=os.path.join(tempfile.mkdtemp(), "tidak-ada.json"), post_room_chat=lambda *a, **k: None,
                    notify_telegram_approval_proposal=lambda item: None, bump_world_chat_version=lambda **k: None,
                    schedule_manager_approvals=lambda: None)
        return (hq, _Patch(server.hq_web, raw_page=lambda url: (True, "Hubungi halo@weddingmitra.co.id")),
                _Patch(server.hq_email, send_reply=lambda u, p, m: sent.append(m) or m["Message-ID"]))

    def test_managers_cannot_send_it_and_ceo_approval_sends_once(self):
        sent = []
        hq, web, mail = self._ready(sent)
        with hq, web, mail, _Patch(server, _manager_decide=lambda *a: ("APPROVE", "ok")):
            res = server.propose_outreach(SPEC, room="GROWTH", agent_id=6, agent_name="Aldo")
            self.assertTrue(res["ok"], res)
            self.assertEqual(server.run_manager_approvals(), 0)
            self.assertEqual(sent, [])
            apv = server.load_autopilot_config()["pendingApprovals"][0]
            self.assertIn("balas 'berhenti'", apv["fullText"])
            self.assertTrue(server.handle_autopilot_approval_action(apv["id"], "approve")["ok"])
            self.assertEqual([m["To"] for m in sent], ["halo@weddingmitra.co.id"])
            self.assertEqual(sent[0]["Subject"], SPEC["subject"])
            self.assertFalse(server.propose_outreach(SPEC, room="GROWTH", agent_id=6)["ok"])
            self.assertIn(sent[0]["Message-ID"], [r.get("sentMessageId") for r in server.load_outreach()["records"].values()])

    def test_only_growth_and_only_real_addresses(self):
        hq, web, mail = self._ready([])
        with hq, web, mail:
            self.assertFalse(server.propose_outreach(SPEC, room="SOCIAL")["ok"])
            bad = server.propose_outreach({**SPEC, "to": "karangan@weddingmitra.co.id"}, room="GROWTH")
            self.assertFalse(bad["ok"])
            self.assertIn("tidak tertulis", bad["error"])


if __name__ == "__main__":
    unittest.main()
