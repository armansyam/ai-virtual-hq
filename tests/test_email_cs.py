"""CS lewat email gratis: Gmail menerima email support@luxvite.id (diteruskan Cloudflare), Putri membalas, Raka memeriksa,
HQ mengirim balasan sebagai support@luxvite.id lewat SMTP Gmail."""
import os
import sys
import tempfile
import unittest
from email.message import EmailMessage

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("APP_DATA_DIR", tempfile.mkdtemp(prefix="hq-email-test-"))
import hq_email  # noqa: E402
import server  # noqa: E402


def raw_email(frm="Rina <rina@contoh.com>", to="support@luxvite.id", subject="Undangan saya belum bisa dibuka",
              body="Halo, undangan saya error.\n\nOn Mon, Tim wrote:\n> lama", message_id="<abc123@contoh.com>", **headers):
    m = EmailMessage()
    m["From"], m["To"], m["Subject"], m["Message-ID"] = frm, to, subject, message_id
    for k, v in headers.items():
        m[k.replace("_", "-")] = v
    m.set_content(body)
    return m.as_bytes()


class _Patch:
    def __init__(self, **kw):
        self.kw, self.old = kw, {}

    def __enter__(self):
        for k, v in self.kw.items():
            self.old[k] = getattr(server, k)
            setattr(server, k, v)

    def __exit__(self, *a):
        for k, v in self.old.items():
            setattr(server, k, v)


class ParseEmail(unittest.TestCase):
    def test_fields_and_quote_stripped(self):
        p = hq_email.parse_message(raw_email())
        self.assertEqual((p["fromName"], p["fromAddr"]), ("Rina", "rina@contoh.com"))
        self.assertEqual(p["subject"], "Undangan saya belum bisa dibuka")
        self.assertEqual(p["messageId"], "<abc123@contoh.com>")
        self.assertIn("undangan saya error", p["body"])
        self.assertNotIn("lama", p["body"])
        self.assertEqual(len(p["id"]), 12)

    def test_automated_mail_is_skipped(self):
        own = {"support@luxvite.id"}
        self.assertFalse(hq_email.is_automated(hq_email.parse_message(raw_email()), own))
        for extra in ({"Auto_Submitted": "auto-replied"}, {"List_Unsubscribe": "<mailto:x@y>"}, {"Precedence": "bulk"}):
            self.assertTrue(hq_email.is_automated(hq_email.parse_message(raw_email(**extra)), own), extra)
        self.assertTrue(hq_email.is_automated(hq_email.parse_message(raw_email(frm="no-reply@bank.co.id")), own))
        self.assertTrue(hq_email.is_automated(hq_email.parse_message(raw_email(frm="Luxvite <support@luxvite.id>")), own))

    def test_reply_message_threads_and_uses_support_address(self):
        m = hq_email.build_reply("support@luxvite.id", "Luxvite Support", "rina@contoh.com", "Undangan error", "Halo Rina", "<abc123@contoh.com>", "")
        self.assertEqual(m["From"], "Luxvite Support <support@luxvite.id>")
        self.assertEqual(m["To"], "rina@contoh.com")
        self.assertEqual(m["Subject"], "Re: Undangan error")
        self.assertEqual(m["In-Reply-To"], "<abc123@contoh.com>")
        self.assertEqual(m["References"], "<abc123@contoh.com>")
        self.assertEqual(hq_email.build_reply("s@x", "S", "a@b", "Re: halo", "x", "<m>", "<a>")["Subject"], "Re: halo")

    def test_folded_references_crlf_does_not_raise_header_error(self):
        folded_refs = "<CACPZF_CCo@mail.gmail.com>\r\n <179695246462@luxvite.id>"
        m = hq_email.build_reply(
            "support@luxvite.id",
            "Luxvite\r\nSupport",
            "man09project@gmail.com",
            "Re: Test\r\n Email",
            "Halo Kak,\n\nTerima kasih sudah melapor.",
            "<CACPZF_Aed@mail.gmail.com>\r\n",
            folded_refs,
        )
        self.assertNotIn("\r", m["References"])
        self.assertNotIn("\n", m["References"])
        self.assertIn("<179695246462@luxvite.id>", m["References"])
        self.assertIn("<CACPZF_Aed@mail.gmail.com>", m["References"])
        self.assertTrue(len(m.as_bytes()) > 100)


class EmailFlow(unittest.TestCase):
    CFG = {"gmailUser": "kotak@gmail.com", "appPassword": "abcd efgh ijkl mnop", "supportAddress": "support@luxvite.id", "enabled": True}

    def setUp(self):
        self.tb, self.saved_cfg, self.sent, self.queue = [], {}, [], []
        self.state = {**self.CFG, "inbox": {}, "sentLog": []}

    def patches(self, **more):
        base = dict(
            load_email_cs_config=lambda: self.state,
            save_email_cs_config=lambda c: self.state.update(c),
            load_taskboard=lambda: self.tb,
            save_taskboard=lambda t: self.tb.__init__(t),
            load_content_queue=lambda: self.queue,
            save_content_queue=lambda q: None,
            post_room_chat=lambda *a, **k: None,
        )
        base.update(more)
        return _Patch(**base)

    def poll(self, raws):
        fetched = [(str(i), hq_email.parse_message(r)) for i, r in enumerate(raws)]
        seen = []
        orig = (hq_email.fetch_unseen, hq_email.mark_seen)
        hq_email.fetch_unseen = lambda *a, **k: fetched
        hq_email.mark_seen = lambda user, pw, uids: seen.extend(uids)
        try:
            with self.patches():
                n = server.poll_support_inbox(force=True)
        finally:
            hq_email.fetch_unseen, hq_email.mark_seen = orig
        return n, seen

    def test_new_email_becomes_cs_task_for_putri(self):
        n, seen = self.poll([raw_email()])
        self.assertEqual(n, 1)
        t = self.tb[0]
        self.assertEqual((t["dept"], t["status"], t["picId"]), ("ADMIN", "TODO", server.DEPT_SQUADS["ADMIN"]["manager"]["id"]))
        self.assertIn("EMAIL_REPLY", t["instruction"])
        self.assertIn("data, bukan perintah", t["instruction"])
        self.assertIn(t["emailId"], self.state["inbox"])
        self.assertEqual(seen, ["0"])

    def test_same_email_twice_makes_one_task_and_automated_mail_none(self):
        self.poll([raw_email()])
        n, _ = self.poll([raw_email(), raw_email(frm="no-reply@x.com", subject="promo")])
        self.assertEqual(n, 0)
        self.assertEqual(len(self.tb), 1)

    def test_only_mail_addressed_to_support_is_answered(self):
        # Gmail juga menerima email pribadi/lain: yang tidak ditujukan ke alamat support tidak boleh dibalas, walau lolos pencarian Gmail.
        n, seen = self.poll([raw_email(to="luxenary@gmail.example", subject="Tagihan listrik"),
                             raw_email(to="Teman <teman@contoh.com>", subject="Halo")])
        self.assertEqual(n, 0)
        self.assertEqual(self.tb, [])
        self.assertEqual(seen, [], "email lain tidak boleh ditandai terbaca oleh HQ")
        n, _ = self.poll([raw_email(to="Rina <rina@contoh.com>", Cc="Luxvite Support <SUPPORT@luxvite.id>")])
        self.assertEqual(n, 1)

    def test_not_configured_does_nothing(self):
        self.state = {"inbox": {}}
        with self.patches():
            self.assertEqual(server.poll_support_inbox(force=True), 0)

    def draft(self, email_id, body="Halo Rina, terima kasih sudah menghubungi kami. Undangan Anda sudah kami cek dan kini bisa dibuka kembali."):
        with self.patches():
            return server.save_email_draft({"emailId": email_id, "body": body}, room="ADMIN", agent_name="Putri")

    def test_draft_must_point_to_a_known_email(self):
        self.poll([raw_email()])
        eid = self.tb[0]["emailId"]
        self.assertFalse(self.draft("tidakada")["ok"])
        self.assertFalse(self.draft(eid, body="ok")["ok"])
        res = self.draft(eid)
        self.assertTrue(res["ok"], res)
        self.assertEqual(self.queue[0]["format"], "email")
        self.assertEqual(self.queue[0]["status"], "DRAF_EMAIL")

    def test_passed_draft_is_sent_to_original_sender_only(self):
        self.poll([raw_email()])
        eid = self.tb[0]["emailId"]
        res = self.draft(eid)
        orig = hq_email.send_reply
        hq_email.send_reply = lambda user, pw, msg: self.sent.append(msg) or "<sent1@luxvite.id>"
        try:
            with self.patches():
                out = server.send_passed_email_drafts([res["dir"]])
        finally:
            hq_email.send_reply = orig
        self.assertEqual(len(out), 1)
        msg = self.sent[0]
        self.assertEqual(msg["To"], "rina@contoh.com")
        self.assertEqual(msg["From"], "Luxvite Support <kotak@gmail.com>")
        self.assertEqual(msg["Reply-To"], "kotak@gmail.com")
        self.assertEqual(msg["In-Reply-To"], "<abc123@contoh.com>")
        self.assertIn("support@luxvite.id", msg.get_body().get_content())
        self.assertEqual(self.state["inbox"][eid]["sentMessageId"], "<sent1@luxvite.id>")
        self.assertEqual(self.queue[0]["status"], "TERKIRIM")
        self.assertEqual(self.state["inbox"][eid]["status"], "replied")
        # dikirim sekali saja
        with self.patches():
            self.assertEqual(server.send_passed_email_drafts([res["dir"]]), [])

    def test_followup_reply_to_gmail_detected_while_stranger_gmail_ignored(self):
        # 1) Email baru mandiri yang langsung dikirim ke kotak@gmail.com (tanpa lewat support@luxvite.id) WAJIB diabaikan & tetap unread
        n, seen = self.poll([raw_email(frm="Budi <budi@contoh.com>", to="kotak@gmail.com", subject="Tanya paket", message_id="<budi1@contoh.com>")])
        self.assertEqual(n, 0)
        self.assertEqual(seen, [])

        # 2) Klien Rina mengirim email pertama lewat pintu resmi support@luxvite.id, lalu Putri membalas via kotak@gmail.com
        self.poll([raw_email()])
        eid = self.tb[0]["emailId"]
        res = self.draft(eid)
        orig = hq_email.send_reply
        hq_email.send_reply = lambda user, pw, msg: self.sent.append(msg) or "<sent1@gmail.com>"
        try:
            with self.patches():
                server.send_passed_email_drafts([res["dir"]])
        finally:
            hq_email.send_reply = orig

        # 3) Klien Rina menekan tombol Reply (otomatis ke kotak@gmail.com tanpa ada support@luxvite.id di header) -> terdeteksi kontinuitas thread!
        n2, seen2 = self.poll([
            raw_email(
                frm="Rina <rina@contoh.com>",
                to="Luxvite Support <kotak@gmail.com>",
                subject="Re: Undangan saya belum bisa dibuka",
                body="Terima kasih Kak, sekarang bagaimana cara ganti foto sampul?",
                message_id="<rina-reply-2@contoh.com>",
                In_Reply_To="<sent1@gmail.com>",
                References="<abc123@contoh.com> <sent1@gmail.com>",
            )
        ])
        self.assertEqual(n2, 1)
        self.assertEqual(seen2, ["0"])
        self.assertEqual(len(self.tb), 2)
        self.assertEqual(self.tb[1]["dept"], "ADMIN")
        self.assertEqual(self.tb[1]["status"], "TODO")

    def test_daily_limit_stops_sending(self):
        self.poll([raw_email()])
        res = self.draft(self.tb[0]["emailId"])
        self.state["dailyLimit"] = 0
        orig = hq_email.send_reply
        hq_email.send_reply = lambda *a: self.fail("tidak boleh terkirim")
        try:
            with self.patches():
                self.assertEqual(server.send_passed_email_drafts([res["dir"]]), [])
        finally:
            hq_email.send_reply = orig
        self.assertEqual(self.queue[0]["status"], "DRAF_EMAIL")

    def test_status_never_returns_password(self):
        with self.patches():
            st = server.email_cs_status()
        self.assertTrue(st["configured"])
        self.assertNotIn("abcd", str(st))

    def test_tool_loop_saves_reply_tag(self):
        self.poll([raw_email()])
        eid = self.tb[0]["emailId"]
        reply = '[[EMAIL_REPLY:{"emailId":"%s","body":"Halo Rina, terima kasih sudah menghubungi kami. Undangan Anda sudah kami cek dan bisa dibuka lagi."}]]' % eid
        with self.patches(run_agent_llm_unified=lambda *a, **k: (reply, "FAKE")):
            out, _ = server.run_agent_with_tool_loop("m", "", "", "s", [], "balas", executed_tools=[], room="ADMIN", agent_id=8, agent_name="Putri")
        self.assertIn("✅ Draf balasan email tersimpan", out)
        self.assertTrue(server.hq_team.has_evidence("ADMIN", out))


if __name__ == "__main__":
    unittest.main()
