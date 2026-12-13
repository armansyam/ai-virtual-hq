"""Kepala departemen merekrut staf sendiri: hanya bila antrean terbukti menumpuk, diputuskan Raka (GM), ada batas jumlah,
dan staf yang tidak menghasilkan selama masa percobaan diberhentikan otomatis."""
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("APP_DATA_DIR", tempfile.mkdtemp(prefix="hq-hire-test-"))
import hq_team  # noqa: E402
import server  # noqa: E402

NOW = 1_800_000_000
SPEC = {"name": "Nadia", "role": "CS DM & Email", "job": "Membalas DM dan email pelanggan dengan data nyata.",
        "output": "Balasan DM/email lulus QA", "kw": ["cs", "dm", "email", "balas", "klien"], "weeklyTarget": 20,
        "reason": "Antrean balasan CS menumpuk."}


def backlog(dept="ADMIN", n=6, hours=30):
    return [{"id": f"t{i}", "dept": dept, "status": "TODO", "createdTs": NOW - hours * 3600} for i in range(n)]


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


class PureRules(unittest.TestCase):
    def tearDown(self):
        hq_team.register_hires([])

    def test_backlog_evidence_needs_old_open_tasks(self):
        ts = lambda t: t["createdTs"]
        self.assertTrue(hq_team.backlog_evidence("ADMIN", backlog(), NOW, ts)["ok"])
        self.assertFalse(hq_team.backlog_evidence("ADMIN", backlog(n=3), NOW, ts)["ok"])
        self.assertFalse(hq_team.backlog_evidence("ADMIN", backlog(hours=2), NOW, ts)["ok"])
        self.assertFalse(hq_team.backlog_evidence("ADMIN", backlog(dept="GROWTH"), NOW, ts)["ok"])

    def test_make_hire_validates_and_numbers_from_101(self):
        m = hq_team.make_hire(SPEC, "ADMIN", NOW)
        self.assertEqual((m["id"], m["room"], m["lead"], m["kpi"]["scope"]), (101, "ADMIN", False, "pic"))
        self.assertEqual(m["skill"], hq_team.TEAM_BY_ID[8]["skill"])
        with self.assertRaises(ValueError):
            hq_team.make_hire({**SPEC, "name": ""}, "ADMIN", NOW)
        with self.assertRaises(ValueError):
            hq_team.make_hire({**SPEC, "name": "Putri"}, "ADMIN", NOW)  # nama sudah dipakai

    def test_registered_hire_joins_squad_and_takes_matching_work(self):
        hire = hq_team.make_hire(SPEC, "ADMIN", NOW)
        hq_team.register_hires([hire])
        self.assertIn(101, hq_team.TEAM_BY_ID)
        self.assertIn(101, [s["id"] for s in hq_team.build_squads()["ADMIN"]["staff"]])
        pic = hq_team.pick_pic("ADMIN", "Balas DM Instagram pelanggan email")
        self.assertEqual(pic["id"], 101)
        self.assertEqual(hq_team.checker_for(pic, "ADMIN")["id"], 8)  # Putri memeriksa, bukan Raka
        hq_team.register_hires([])
        self.assertNotIn(101, hq_team.TEAM_BY_ID)

    def test_limits(self):
        # Default: tanpa batas kuota kaku (hak penuh Manager & GM selama efisien)
        self.assertIsNone(hq_team.HIRE_LIMIT_PER_DEPT)
        self.assertIsNone(hq_team.HIRE_LIMIT_TOTAL)
        hires = []
        for i in range(4):
            h = hq_team.make_hire({**SPEC, "name": ("Satu", "Dua", "Tiga", "Empat")[i]}, "ADMIN", NOW)
            hires.append(h)
            hq_team.register_hires(hires)
        self.assertTrue(hq_team.hire_room_left("ADMIN"))
        self.assertTrue(hq_team.hire_room_left("FINANCE"))

    def test_idle_hire_after_probation(self):
        h = {**hq_team.make_hire(SPEC, "ADMIN", NOW - 15 * 86400), "status": "AKTIF"}
        self.assertEqual(hq_team.idle_hires([h], [], NOW), [101])
        ev = [{"taskId": "x", "picId": 101, "result": "PASS", "ts": NOW - 3 * 86400}]
        self.assertEqual(hq_team.idle_hires([h], ev, NOW), [])
        young = {**h, "hiredTs": NOW - 3 * 86400}
        self.assertEqual(hq_team.idle_hires([young], [], NOW), [])


class ServerFlow(unittest.TestCase):
    def setUp(self):
        self.hires, self.approvals, self.chat, self.tb = [], [], [], backlog()
        self.lead_answer = '{"hire": true, "name": "Nadia", "role": "CS DM & Email", "job": "Membalas DM dan email.", "output": "Balasan lulus QA", "kw": ["cs","dm","email"], "weeklyTarget": 20, "reason": "6 tugas CS menunggu > 24 jam"}'

    def tearDown(self):
        hq_team.register_hires([])
        server._refresh_team()

    def patches(self, **more):
        base = dict(
            load_hires=lambda: self.hires,
            save_hires=lambda h: self.hires.__setitem__(slice(None), list(h)),
            load_taskboard=lambda: self.tb,
            load_performance_log=lambda: [],
            post_room_chat=lambda *a, **k: self.chat.append(a),
            _task_created_ts=lambda t: t["createdTs"],
            _queue_agent_action_for_ceo_approval=lambda kind, title, detail, payload, room="", agent_id=None, agent_name="":
                self.approvals.append({"kind": kind, "dept": room, "agentId": agent_id, "payload": payload, "detail": detail}) or {"ok": True},
            run_agent_llm_unified=lambda *a, **k: (self.lead_answer, "FAKE"),
            _office_paused=lambda: False,
        )
        base.update(more)
        return _Patch(server, **base)

    def test_lead_proposes_only_when_backlog_and_raka_decides(self):
        with self.patches():
            n = server.review_team_capacity(now=NOW)
        self.assertEqual(n, 1)
        apv = self.approvals[0]
        self.assertEqual((apv["kind"], apv["dept"], apv["agentId"]), ("HIRE_STAFF", "ADMIN", 8))
        self.assertEqual(server.pick_approval_reviewer(apv)["id"], hq_team.GM_ID)
        self.assertIn("6 tugas", apv["detail"])
        self.assertEqual(self.hires[0]["status"], "MENUNGGU_GM")
        # tidak bertanya ulang selama masa jeda
        with self.patches():
            self.assertEqual(server.review_team_capacity(now=NOW + 3600), 0)

    def test_no_backlog_no_question(self):
        self.tb = backlog(n=2)
        asked = []
        with self.patches(run_agent_llm_unified=lambda *a, **k: asked.append(1) or ("{}", "F")):
            self.assertEqual(server.review_team_capacity(now=NOW), 0)
        self.assertEqual(asked, [])

    def test_lead_may_decline(self):
        self.lead_answer = '{"hire": false, "reason": "cukup diatur ulang prioritas"}'
        with self.patches():
            self.assertEqual(server.review_team_capacity(now=NOW), 0)
        self.assertEqual(self.approvals, [])

    def test_approved_hire_starts_working(self):
        with self.patches():
            server.review_team_capacity(now=NOW)
            server.hire_decided(self.approvals[0], "approve")
        self.assertEqual(self.hires[0]["status"], "AKTIF")
        self.assertIn(self.hires[0]["id"], hq_team.TEAM_BY_ID)
        self.assertIn(self.hires[0]["id"], [s["id"] for s in server.DEPT_SQUADS["ADMIN"]["staff"]])
        self.assertIn(self.hires[0]["id"], [a["id"] for a in server.load_roster()["agents"]])

    def test_rejected_hire(self):
        with self.patches():
            server.review_team_capacity(now=NOW)
            server.hire_decided(self.approvals[0], "dismiss")
        self.assertEqual(self.hires[0]["status"], "DITOLAK")
        self.assertNotIn(self.hires[0]["id"], hq_team.TEAM_BY_ID)

    def test_idle_hire_is_let_go(self):
        with self.patches():
            server.review_team_capacity(now=NOW)
            server.hire_decided(self.approvals[0], "approve")
            hid = self.hires[0]["id"]
            self.hires[0]["hiredTs"] = NOW - 20 * 86400
            server.review_hires(now=NOW)
        self.assertEqual(self.hires[0]["status"], "BERHENTI")
        self.assertNotIn(hid, hq_team.TEAM_BY_ID)

    def test_new_hire_uses_lead_model(self):
        with self.patches(load_saved_config=lambda: {"agent_models": {"8": "mac-hermes"}, "models": [{"id": "lain"}, {"id": "mac-hermes", "endpoint": "http://x"}]}):
            server.review_team_capacity(now=NOW)
            server.hire_decided(self.approvals[0], "approve")
            mid, ep, _ = server._resolve_agent_model_creds(self.hires[0]["id"])
        self.assertEqual((mid, ep), ("mac-hermes", "http://x"))

    def test_manager_can_hire_and_dismiss_via_team_tool_in_ceo_chat(self):
        with self.patches(
            bump_world_chat_version=lambda **k: None,
            load_saved_config=lambda: {
                "agent_models": {"8": "luxvite-team", "101": "Gemini 4 Neon (High)"},
                "models": [{"id": "luxvite-team", "endpoint": "http://127.0.0.1:20128/v1", "apiKey": "sk-test"}],
            },
        ):
            # Non-lead staff cannot hire
            ok_s, msg_s = server.team_hire_staff(2, "Cleo", "SOCIAL", SPEC, direct_approve=True)
            self.assertFalse(ok_s)
            self.assertIn("Kepala Departemen", msg_s)

            # Manager cannot hire for another department
            ok_w, _ = server.team_hire_staff(8, "Putri", "ADMIN", {**SPEC, "dept": "THEMES"}, direct_approve=True)
            self.assertFalse(ok_w)

            # Manager hires for own department in CEO chat -> immediately AKTIF (no hard cap)
            ok_h, msg_h = server.team_hire_staff(8, "Putri", "ADMIN", SPEC, direct_approve=True)
            self.assertTrue(ok_h, msg_h)
            self.assertEqual(self.hires[0]["status"], "AKTIF")
            self.assertIn(101, hq_team.TEAM_BY_ID)

            # Explicit model set on #101 in UI is ALWAYS honored independently of GM/Manager's model!
            mid, _, _ = server._resolve_agent_model_creds(101)
            self.assertEqual(mid, "Gemini 4 Neon (High)")

            # Manager can update hired staff's jobdesk, role, keywords, and weeklyTarget
            with _Patch(server, load_jobdesk_overrides=lambda: {}, save_jobdesk_overrides=lambda d: None):
                ok_u, msg_u = server.team_update_staff(
                    8, "Putri", "ADMIN",
                    {"name": "Nadia", "role": "Spesialis Eskalasi VIP", "job": "Menangani komplain prioritas & domain klien.", "weeklyTarget": 15}
                )
                self.assertTrue(ok_u, msg_u)
                self.assertEqual(hq_team.TEAM_BY_ID[101]["role"], "Spesialis Eskalasi VIP")
                self.assertEqual(hq_team.TEAM_BY_ID[101]["kpi"]["target"], 15)

            # Core team member cannot be dismissed
            ok_c, _ = server.team_dismiss_hire(10, "Raka", "ADMIN", {"name": "Putri"})
            self.assertFalse(ok_c)

            # Hired assistant can be dismissed by their manager
            ok_d, msg_d = server.team_dismiss_hire(8, "Putri", "ADMIN", {"name": "Nadia", "reason": "Beban selesai"})
            self.assertTrue(ok_d, msg_d)
            self.assertEqual(self.hires[0]["status"], "BERHENTI")
            self.assertNotIn(101, hq_team.TEAM_BY_ID)


if __name__ == "__main__":
    unittest.main()
