"""Kampanye DM kata kunci: aturannya disusun Growth (mode kode, pemakaian per kode, syarat follow, diskon), diputuskan Keuangan,
lalu sistem membuat kupon di luxvite.id dan Putri mencantumkannya di balasan DM."""
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("APP_DATA_DIR", tempfile.mkdtemp(prefix="hq-dmc-test-"))
import hq_social  # noqa: E402
import server  # noqa: E402

PAGE, IG = "111", "222"


def iso(minutes_ago=2):
    return (datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)).strftime("%Y-%m-%dT%H:%M:%S+0000")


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


SPEC = {"name": "Follow & DM LUXFOLLOW", "keyword": "luxfollow", "discountPercent": 15, "validDays": 7, "requireFollow": True,
        "codeMode": "per_user", "usesPerCode": 2, "codePrefix": "LUX", "maxCodes": 30, "activeDays": 14}


class Campaign(unittest.TestCase):
    def setUp(self):
        self.state = {"enabled": True, "inbox": {}, "sentLog": [], "campaigns": {}}
        self.tb, self.queue, self.approvals, self.mcp, self.chat = [], [], [], [], []
        self.following = True
        self.mcp_ok = True
        self.text = "Halo kak, LUXFOLLOW ya"

    def mcp_call(self, tool, args=None, room="", **k):
        self.mcp.append((tool, dict(args or {}), room))
        return {"ok": True, "result": {"code": (args or {}).get("code")}} if self.mcp_ok else {"ok": False, "error": "Batas kupon aktif tercapai"}

    def patches(self, **more):
        base = dict(
            load_dm_cs_config=lambda: self.state,
            save_dm_cs_config=lambda c: self.state.update(c),
            load_taskboard=lambda: self.tb,
            save_taskboard=lambda t: self.tb.__init__(t),
            load_content_queue=lambda: self.queue,
            save_content_queue=lambda q: None,
            post_room_chat=lambda *a, **k: self.chat.append(a),
            _social_dm_ids=lambda: {"pageId": PAGE, "igUserId": IG},
            call_remote_mcp_tool=self.mcp_call,
            _queue_agent_action_for_ceo_approval=lambda kind, title, detail, payload, room="", agent_id=None, agent_name="":
                self.approvals.append({"kind": kind, "dept": room, "agentId": agent_id, "payload": payload}) or {"ok": True},
        )
        base.update(more)
        return _Patch(server, **base)

    def propose(self, spec=None, room="GROWTH"):
        with self.patches():
            return server.propose_dm_campaign(dict(spec or SPEC), room=room, agent_id=6, agent_name="Tara")

    def activate(self, spec=None):
        res = self.propose(spec)
        with self.patches():
            server.dm_campaign_decided({"kind": "DM_CAMPAIGN", "payload": {"campaignId": res["campaignId"]}}, "approve")
        return res["campaignId"]

    def poll(self, sender="u9", username="rina.w", mid="m1"):
        convo = {"id": f"c_{sender}", "platform": "instagram",
                 "messages": [{"id": mid, "from": {"id": sender, "username": username}, "message": self.text, "created_time": iso()}]}
        prof = lambda igsid: {"username": username, "is_user_follow_business": self.following}
        with _Patch(hq_social, dm_conversations=lambda p, limit=15: [convo] if p == "instagram" else [], ig_user_profile=prof):
            with self.patches():
                return server.poll_social_dms(force=True)

    def test_growth_proposal_goes_to_finance(self):
        res = self.propose()
        self.assertTrue(res["ok"], res)
        apv = self.approvals[0]
        self.assertEqual((apv["kind"], apv["dept"]), ("DM_CAMPAIGN", "FINANCE"))
        self.assertEqual(server.pick_approval_reviewer(apv)["id"], server.DEPT_SQUADS["FINANCE"]["manager"]["id"])
        self.assertEqual(self.state["campaigns"][res["campaignId"]]["status"], "MENUNGGU_KEUANGAN")

    def test_only_growth_can_propose_and_spec_is_validated(self):
        self.assertFalse(self.propose(room="ADMIN")["ok"])
        self.assertFalse(self.propose({**SPEC, "codeMode": "acak"})["ok"])
        self.assertFalse(self.propose({**SPEC, "keyword": ""})["ok"])
        self.assertFalse(self.propose({**SPEC, "codePrefix": "lux!"})["ok"])

    def test_pending_campaign_does_nothing(self):
        self.propose()
        self.poll()
        self.assertEqual(self.mcp, [])
        self.assertNotIn("KAMPANYE", self.tb[0]["instruction"])

    def test_per_user_code_uses_team_settings(self):
        self.activate()
        self.poll()
        tool, args, room = self.mcp[0]
        self.assertEqual((tool, room), ("luxvite_create_coupon", "GROWTH"))
        self.assertEqual(args["code"], "LUXRINAW")
        self.assertEqual((args["quotaLimit"], args["discountPercent"], args["validDays"]), (2, 15, 7))
        self.assertIn("LUXRINAW", self.tb[0]["instruction"])
        dm = next(iter(self.state["inbox"].values()))
        self.assertEqual(dm["couponCode"], "LUXRINAW")

    def test_shared_code_made_once_on_approval(self):
        self.activate({**SPEC, "codeMode": "shared", "sharedQuota": 40, "codePrefix": "LUXDES"})
        self.assertEqual(self.mcp[0][1]["code"], "LUXDES")
        self.assertEqual(self.mcp[0][1]["quotaLimit"], 40)
        self.poll()
        self.poll(sender="u7", username="budi", mid="m7")
        self.assertEqual(len(self.mcp), 1)
        self.assertIn("LUXDES", self.tb[0]["instruction"])

    def test_not_following_gets_no_code(self):
        self.activate()
        self.following = False
        self.poll()
        self.assertEqual(self.mcp, [])
        self.assertIn("belum follow", self.tb[0]["instruction"])

    def test_same_account_claims_once(self):
        cid = self.activate()
        self.poll()
        self.state["inbox"] = {}
        self.poll(mid="m2")
        self.assertEqual(len(self.mcp), 1)
        self.assertIn("sudah pernah", self.tb[0]["instruction"])
        self.assertEqual(len(self.state["campaigns"][cid]["claims"]), 1)

    def test_quota_full(self):
        self.activate({**SPEC, "maxCodes": 1})
        self.poll()
        self.poll(sender="u7", username="budi", mid="m7")
        self.assertEqual(len(self.mcp), 1)
        self.assertIn("kuota", self.tb[0]["instruction"].lower())

    def test_coupon_refused_by_server(self):
        self.activate()
        self.mcp_ok = False
        self.poll()
        self.assertIn("belum bisa dibuat", self.tb[0]["instruction"])
        self.assertNotIn("couponCode", next(iter(self.state["inbox"].values())))

    def test_reply_must_carry_the_code(self):
        self.activate()
        self.poll()
        did = self.tb[0]["dmId"]
        with self.patches():
            bad = server.save_dm_draft({"dmId": did, "body": "Halo kak, terima kasih sudah follow ya!"})
            good = server.save_dm_draft({"dmId": did, "body": "Halo kak, ini kodenya LUXRINAW, diskon 15% berlaku 7 hari ya!"})
        self.assertFalse(bad["ok"])
        self.assertTrue(good["ok"], good)

    def test_rejected_campaign(self):
        res = self.propose()
        with self.patches():
            server.dm_campaign_decided({"kind": "DM_CAMPAIGN", "payload": {"campaignId": res["campaignId"]}}, "dismiss")
        self.assertEqual(self.state["campaigns"][res["campaignId"]]["status"], "DITOLAK")

    def test_tool_loop_tag(self):
        import json
        reply = "[[DM_CAMPAIGN:" + json.dumps(SPEC) + "]]"
        with self.patches(run_agent_llm_unified=lambda *a, **k: (reply, "FAKE")):
            out, _ = server.run_agent_with_tool_loop("m", "", "", "s", [], "x", executed_tools=[], room="GROWTH", agent_id=6, agent_name="Tara")
        self.assertIn("✅ Kampanye DM diajukan", out)
        self.assertTrue(server.hq_team.has_evidence("GROWTH", out))


if __name__ == "__main__":
    unittest.main()
