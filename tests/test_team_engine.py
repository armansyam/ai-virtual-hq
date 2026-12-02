"""Uji Tim Inti: pembagian tugas, kuota, anti-pengulangan, papan kinerja, dan mesin PIC -> QA (model AI dipalsukan, tanpa jaringan).
Jalankan: python3 -m unittest discover -s tests"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_TMP = tempfile.mkdtemp(prefix="hq-test-")
os.environ["APP_DATA_DIR"] = _TMP
import hq_team  # noqa: E402
import hq_visual  # noqa: E402
import server  # noqa: E402


def tearDownModule():
    shutil.rmtree(_TMP, ignore_errors=True)


def ev(task, pic, result="PASS", rnd=0, dept="SOCIAL", ts=None):
    return {"ts": ts or time.time(), "taskId": task, "dept": dept, "picId": pic, "checkerId": 17, "result": result, "round": rnd}


class TeamRules(unittest.TestCase):
    def test_every_dept_has_lead_and_maker(self):
        for d, sq in hq_team.build_squads().items():
            self.assertTrue(hq_team.makers(d), d)
            self.assertNotEqual(sq["manager"]["id"], hq_team.GM_ID)

    def test_ids_and_names_unique(self):
        self.assertEqual(len(hq_team.TEAM_BY_ID), len(hq_team.TEAM))
        self.assertEqual(len({m["name"] for m in hq_team.TEAM}), len(hq_team.TEAM))

    def test_checker_is_never_the_maker(self):
        for d in hq_team.DEPT_KEYS:
            for m in hq_team.makers(d):
                self.assertNotEqual(hq_team.checker_for(m, d)["id"], m["id"])

    def test_pick_pic(self):
        self.assertEqual(hq_team.pick_pic("SOCIAL", "Buat reels tema Bugis")["name"], "Arka")
        self.assertEqual(hq_team.pick_pic("SOCIAL", "Carousel checklist H-90")["name"], "Cleo")
        self.assertEqual(hq_team.pick_pic("GROWTH", "Outreach mitra WO Makassar")["name"], "Aldo")
        self.assertEqual(hq_team.pick_pic("GROWTH", "Artikel SEO undangan khitanan")["name"], "Tara")
        self.assertEqual(hq_team.pick_pic("SOCIAL", "Carousel", pic_id=1)["name"], "Arka")
        self.assertEqual(hq_team.pick_pic("SOCIAL", "Sprint pendaftar", delivered={2: 4, 1: 0})["name"], "Arka")
        # "wo" tidak boleh cocok di dalam kata lain ("workshop")
        self.assertEqual(hq_team.pick_pic("GROWTH", "Artikel workshop")["name"], "Tara")

    def test_evidence_gate(self):
        self.assertFalse(hq_team.has_evidence("SOCIAL", "✅ File hasil kerja tersimpan: x"))
        self.assertTrue(hq_team.has_evidence("SOCIAL", "✅ Reels dirender jadi video: x"))
        self.assertFalse(hq_team.has_evidence("THEMES", "✅ File hasil kerja tersimpan", "Draf tema wedding"))
        self.assertTrue(hq_team.has_evidence("THEMES", "✅ File hasil kerja tersimpan", "Data demo 5 tema hero"))
        self.assertFalse(hq_team.has_evidence("FINANCE", "Rencana saja"))

    def test_duplicates(self):
        today = time.strftime("%Y-%m-%d")
        audit = {"dept": "ENGINEERING", "title": "Audit Kesehatan Produksi & Funnel Registrasi-Checkout Live", "status": "REVISI", "updatedAt": today}
        self.assertTrue(hq_team.find_duplicate("Audit Kesehatan Produksi dan Funnel Registrasi Checkout", "ENGINEERING", [audit]))
        self.assertFalse(hq_team.find_duplicate("Audit Kesehatan Produksi dan Funnel Registrasi Checkout", "FINANCE", [audit]))
        old_done = {**audit, "status": "DONE", "updatedAt": "2020-01-01"}
        self.assertFalse(hq_team.find_duplicate(audit["title"], "ENGINEERING", [old_done]))

    def test_quota(self):
        self.assertTrue(hq_team.dept_quota("FINANCE", [])["open"])
        self.assertFalse(hq_team.dept_quota("FINANCE", [ev("a", 29, dept="FINANCE")])["open"])
        self.assertFalse(hq_team.dept_quota("FINANCE", [], active_tasks=1)["open"])
        self.assertFalse(hq_team.dept_quota("GROWTH", [], backlog=8)["open"])
        fails = [ev(f"t{i}", 29, "REVISI", dept="FINANCE") for i in range(3)]
        self.assertFalse(hq_team.dept_quota("FINANCE", fails)["open"])
        last_week = [ev("a", 29, dept="FINANCE", ts=time.time() - 8 * 86400)]
        self.assertTrue(hq_team.dept_quota("FINANCE", last_week)["open"])

    def test_routine_created_once(self):
        self.assertEqual(hq_team.routine_due("FINANCE", [], [])[0]["name"], "Tika")
        running = [{"dept": "FINANCE", "title": hq_team.ROUTINES[29][0], "status": "IN_PROGRESS", "updatedAt": time.strftime("%Y-%m-%d")}]
        self.assertIsNone(hq_team.routine_due("FINANCE", [], running))
        self.assertIsNone(hq_team.routine_due("FINANCE", [ev("a", 29, dept="FINANCE")], []))

    def test_scoreboard(self):
        events = [ev("a", 2, "REVISI"), ev("a", 2, "PASS", 1), ev("b", 2, "PASS"), ev("c", 1, "REVISI", 1)]
        today = time.strftime("%Y-%m-%d %H:%M:%S")
        queue = [{"agentName": "Cleo", "createdAt": today, "status": "POSTED"}, {"agentName": "Cleo", "createdAt": today, "status": "REJECTED"}]
        usage = [{"agentName": "Cleo", "tsEpoch": time.time()}, {"agentName": "Senna (QA)", "tsEpoch": time.time()}]
        b = hq_team.build_scoreboard(events, queue, usage, business=[], tasks=[{"status": "REVISI", "picId": 1, "dept": "SOCIAL"}])
        row = {r["name"]: r for r in b["rows"]}
        self.assertEqual((row["Cleo"]["done"], row["Cleo"]["firstPassPct"], row["Cleo"]["used"], row["Cleo"]["rejected"], row["Cleo"]["calls"]), (2, 50, 1, 1, 1))
        self.assertEqual((row["Arka"]["done"], row["Arka"]["waitingCeo"]), (0, 1))
        self.assertEqual((row["Senna"]["done"], row["Senna"]["calls"], row["Senna"]["checked"]), (2, 1, 4))
        self.assertEqual(row["Raka"]["status"], "BELUM DITETAPKAN")
        self.assertEqual(b["summary"]["target"], sum(m["kpi"]["target"] for m in hq_team.TEAM if m["kpi"]["scope"] == "pic"))


class Engine(unittest.TestCase):
    """Mesin kerja dengan model palsu; setiap skenario menghitung berapa kali AI dipanggil."""

    def setUp(self):
        for f in (server.TASKBOARD_FILE, server.PERFORMANCE_LOG_FILE, server.CONTENT_QUEUE_FILE):
            if os.path.exists(f):
                os.remove(f)
        self.calls = []
        self.saved = {}
        self.vault = []
        self.stub("build_company_context_block", lambda *a, **k: "")
        self.stub("build_dynamic_mcp_context_with_trace", lambda *a, **k: ("", []))
        self.stub("generate_data_driven_coordination_event", lambda *a, **k: {})
        self.stub("dispatch_deliverable_webhook", lambda **k: None)
        self.stub("record_decision_to_obsidian_vault", lambda **k: self.vault.append(k))
        self.stub("_office_paused", lambda: False)
        self.stub("run_agent_with_tool_loop", self.fake_agent)
        self.pic_reply, self.qa_reply = "✅ File hasil kerja tersimpan: `x`", "[[GATE:PASS]] ok"

    def stub(self, name, fn):
        self.saved.setdefault(name, getattr(server, name))
        setattr(server, name, fn)

    def tearDown(self):
        for k, v in self.saved.items():
            setattr(server, k, v)

    def fake_agent(self, *a, agent_name="", executed_tools=None, **k):
        self.calls.append(agent_name)
        if agent_name.endswith("(QA)"):
            return self.qa_reply, "palsu"
        if isinstance(self.pic_reply, Exception):
            raise self.pic_reply
        if executed_tools is not None:
            executed_tools.append({"tool": "File Hasil", "source": "CONTENT", "summary": "content-queue/uji/x.md"})
        return self.pic_reply, "palsu"

    def run_task(self, **kw):
        item = {"id": "t1", "title": "Laporan kesehatan keuangan", "dept": "FINANCE", "instruction": "Tulis laporan", **kw}
        server._execute_single_department_project(item)
        return next(t for t in server.load_taskboard() if t["id"] == "t1")

    def test_pass_uses_one_maker_one_checker(self):
        t = self.run_task()
        self.assertEqual((t["status"], t["picName"], t["checkerName"]), ("DONE", "Tika", "Raka"))
        self.assertEqual(self.calls, ["Tika", "Raka (QA)"])
        self.assertEqual(server.load_performance_log()[0]["result"], "PASS")
        self.assertEqual(len(self.vault), 1)
        self.assertTrue(os.path.exists(os.path.join(server.DATA_DIR, t["artifactFile"])))

    def test_no_evidence_skips_qa_then_stops_after_one_revision(self):
        self.pic_reply = "Rencana kerja panjang tanpa file"
        t = self.run_task()
        self.assertEqual((t["status"], t["revisionRound"]), ("TODO", 1))
        server._execute_single_department_project(t)
        t = server.load_taskboard()[0]
        self.assertEqual(t["status"], "REVISI")
        self.assertEqual(self.calls, ["Tika", "Tika"])
        self.assertEqual(self.vault, [])

    def test_needs_ceo_stops_without_retry(self):
        self.qa_reply = "[[GATE:BUTUH_CEO]] perlu kunci Midtrans"
        self.assertEqual(self.run_task()["status"], "BUTUH_CEO")
        self.assertEqual(server.dept_quota_status("FINANCE")["passed"], 0)

    def test_missing_gate_tag_is_not_pass(self):
        self.qa_reply = "Kelihatannya bagus, PASS"
        self.assertEqual(self.run_task()["status"], "TODO")

    def test_gm_cannot_rerun_stuck_task(self):
        server.save_taskboard([{"id": "macet", "title": "Audit", "dept": "ENGINEERING", "status": "REVISI"}])
        self.assertTrue(server._gm_decision_block({"taskId": "macet"}, "EXECUTE_EXISTING"))
        server.save_taskboard([{"id": "macet", "title": "Audit", "dept": "ENGINEERING", "status": "TODO"}])
        self.assertFalse(server._gm_decision_block({"taskId": "macet"}, "EXECUTE_EXISTING"))

    def test_gm_cannot_exceed_quota_or_repeat(self):
        server.record_performance("a", "x", "FINANCE", hq_team.TEAM_BY_ID[29], hq_team.GM, "PASS")
        self.assertIn("target minggu ini", server._gm_decision_block({"delegateDept": "FINANCE", "taskTitle": "Simulasi kupon"}, "CREATE_AND_EXECUTE"))
        server.save_taskboard([{"id": "z", "title": "Paket outreach mitra WO Makassar", "dept": "GROWTH", "status": "REVISI", "updatedAt": time.strftime("%Y-%m-%d")}])
        self.assertIn("mengulang", server._gm_decision_block({"delegateDept": "GROWTH", "taskTitle": "Paket outreach mitra WO Makassar"}, "CREATE_AND_EXECUTE"))

    def test_revision_supersedes_previous_output(self):
        server.save_content_queue([{"id": "q", "dir": "content-queue/uji", "status": "SIAP_DIPAKAI", "dept": "FINANCE"}])
        self.qa_reply = "[[GATE:REVISI]] angka salah"
        self.run_task()
        self.assertEqual(server.load_content_queue()[0]["status"], "ARSIP")

    def test_error_gives_up_after_limit_and_is_recorded(self):
        self.pic_reply = RuntimeError("rusak")
        self.assertEqual(self.run_task()["status"], "TODO")
        self.assertEqual(self.run_task()["status"], "GAGAL")
        self.assertEqual(server.load_performance_log()[-1]["result"], "GAGAL")

    def test_model_outage_not_counted(self):
        self.pic_reply = RuntimeError("Antigravity CLI (x) gagal merespons (exit 3: quota)")
        t = self.run_task()
        self.assertEqual((t["status"], t.get("failCount")), ("TODO", None))
        self.assertEqual(server.load_performance_log(), [])
        server._MODEL_OUTAGE["until"] = 0

    def test_handoff_respects_quota_and_depth(self):
        self.qa_reply = '[[GATE:PASS]] ok\n[[HANDOFF_DEPT:{"toDept":"GROWTH","title":"Artikel BEP","brief":"tulis"}]]'
        self.run_task()
        self.assertEqual(sum(1 for t in server.load_taskboard() if t.get("handoffFrom") == "FINANCE"), 1)
        ho = next(t for t in server.load_taskboard() if t.get("handoffFrom"))
        self.qa_reply = '[[GATE:PASS]] ok\n[[HANDOFF_DEPT:{"toDept":"ADMIN","title":"Panduan baru","brief":"tulis"}]]'
        server._execute_single_department_project(ho)
        self.assertEqual(sum(1 for t in server.load_taskboard() if t.get("dept") == "ADMIN"), 0)

    def test_open_outputs_never_fall_off_queue(self):
        old = [{"id": f"o{i}", "status": "SIAP_POSTING"} for i in range(130)]
        server.save_content_queue(old)
        self.assertEqual(len(server.load_content_queue()), 130)

    def test_self_plan_routine_needs_no_planning_call(self):
        self.stub("check_daily_token_budget", lambda: {})
        self.stub("run_agent_llm_unified", lambda *a, **k: self.fail("rutin tidak boleh memanggil AI untuk merencanakan"))
        server.run_autonomous_department_self_plan("FINANCE")
        self.assertEqual(self.calls, ["Tika", "Raka (QA)"])
        server.run_autonomous_department_self_plan("FINANCE")
        self.assertEqual(self.calls, ["Tika", "Raka (QA)"], "kuota penuh: tidak ada kerja tambahan")


def good_carousel():
    return [
        {"layout": "phones", "tone": "ink", "label": "Tema", "headline": "Setiap acara *punya wajahnya.*", "themes": ["bugis", "kalandra", "toga"]},
        {"layout": "photo", "tone": "cream", "label": "Adat", "headline": "Adat Nusantara, *di layar ponsel.*", "theme": "bugis", "photo": "hero"},
        {"layout": "rsvp", "tone": "black", "label": "RSVP", "headline": "Siapa yang hadir, *terlihat saat itu juga.*", "items": ["A|Hadir", "B|Hadir", "C|Ragu-ragu"]},
        {"layout": "cta", "tone": "wine", "label": "Coba", "headline": "Buka demonya *malam ini.*", "button": "luxvite.id/demo"},
    ]


class Visual(unittest.TestCase):
    """Aturan yang mencegah konten kembali 'default'."""
    T = {"bugis", "kalandra", "toga"}

    def errs(self, slides, fmt="carousel"):
        return " | ".join(hq_visual.validate_slides(slides, fmt, self.T, ["ui.webp"]))

    def test_good_carousel_passes(self):
        self.assertEqual(self.errs(good_carousel()), "")

    def test_old_default_style_is_rejected(self):
        s = good_carousel()
        s[0] = {"layout": "statement", "tone": "ink", "label": "Info", "headline": "Kenapa Harus Tebak-Tebak Tampilan Undanganmu?", "body": "x" * 300}
        e = self.errs(s)
        for part in ("tepat satu bagian miring", "Huruf Besar", "klise", "maks 130", "slide 1 harus visual"):
            self.assertIn(part, e)

    def test_rhythm_rules(self):
        s = good_carousel()
        for x in s:
            x["tone"] = "ink"
        self.assertIn("3 tone", self.errs(s))
        s = good_carousel()
        s[2] = {**s[1], "photo": "hero"}
        self.assertIn("berurutan", self.errs(s))

    def test_inactive_theme_rejected(self):
        s = good_carousel()
        s[1]["theme"] = "toraja"
        self.assertIn("tidak aktif", self.errs(s))

    def test_single_needs_one_slide(self):
        self.assertEqual(self.errs(good_carousel()[:1], "single"), "")
        self.assertIn("wajib 1-1", self.errs(good_carousel(), "single"))

    def test_packages_come_from_live_data(self):
        rows = hq_visual.package_items([{"name": "Serenade", "price": 99000, "capabilities": ["music", "gallery"]},
                                        {"name": "Symphony", "price": 149000, "capabilities": ["qr_checkin", "guest_memories"]},
                                        {"name": "Eternity", "price": 249000, "capabilities": ["qr_checkin", "guest_memories", "custom_domain"]}])
        self.assertEqual(rows[0], "Serenade|Undangan, daftar tamu, RSVP, dan musik latar.|Rp99.000")
        self.assertEqual(rows[2], "Eternity|Ditambah domain pribadi.|Rp249.000")

    def reel(self, **kw):
        return {"kind": "tema", "theme": "bugis", "title": "Bugis", "label": "Tema adat", "subtitle": "Merah dan emas adat Bugis.",
                "caption": "Bugis — tema adat merah dan emas. Hitung mundur, galeri, dan RSVP.\nCoba demonya: luxvite.id/demo", **kw}

    def test_reel_rules(self):
        ok = lambda r, **k: " | ".join(hq_visual.validate_reel(r, self.T, ["ui.webp"], **k))
        self.assertEqual(ok(self.reel()), "")
        self.assertIn("harga", ok(self.reel(caption=self.reel()["caption"] + " Mulai Rp99 ribu")))
        self.assertIn("generik", ok(self.reel(subtitle="Kemewahan yang dirancang untukmu.")))
        self.assertIn("sudah tayang", ok(self.reel(), taken={"bugis"}))
        self.assertIn("ditahan", ok(self.reel(), on_hold={"bugis"}))

    def test_alur_rules(self):
        sc = {"step": "01 · Tema", "title": "Dari minimalis *sampai adat*", "caption": "Pilih tema yang terasa seperti kalian.", "visual": {"type": "phone", "theme": "bugis"}}
        last = {**sc, "step": "luxvite.id", "visual": {"type": "fan", "themes": ["bugis", "kalandra", "toga"]}}
        r = {"kind": "alur", "scenes": [sc, sc, sc, last], "caption": "Undangan selesai dari ponsel, malam ini juga.\nCoba: luxvite.id/demo"}
        self.assertEqual(hq_visual.validate_reel(r, self.T, []), [])
        r["scenes"] = [sc] * 4
        self.assertIn("2 jenis visual", " ".join(hq_visual.validate_reel(r, self.T, [])))

    def test_low_visual_score_is_rejected(self):
        self.assertIn("4/10", server._critique_rejection({"score": 4, "blocking": [], "fixes": ["ganti foto"]}))
        self.assertIn("PEMBLOKIR", server._critique_rejection({"score": 9, "blocking": ["teks terpotong"], "fixes": []}))
        self.assertEqual(server._critique_rejection({"score": 8, "blocking": [], "fixes": ["kecil"]}), "")
        self.assertEqual(server._critique_rejection(None), "")


class Frontend(unittest.TestCase):
    """index.html pernah ter-commit dengan 23 baris hilang sehingga seluruh aplikasi berhenti; sintaksnya kini ikut diuji."""

    def setUp(self):
        with open(os.path.join(ROOT, "index.html"), encoding="utf-8") as f:
            self.html = f.read()

    def test_script_parses(self):
        node = shutil.which("node") or os.path.expanduser("~/.local/node/bin/node")
        if not os.path.exists(node):
            self.skipTest("node tidak terpasang")
        js = max(re.findall(r"<script(?![^>]*src)[^>]*>([\s\S]*?)</script>", self.html), key=len)
        path = os.path.join(_TMP, "page.js")
        with open(path, "w", encoding="utf-8") as f:
            f.write(js)
        r = subprocess.run([node, "--check", path], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr[:400])

    def test_agents_match_team(self):
        block = self.html[self.html.index("    const agents = [\n"):]
        block = block[:block.index("\n    ];\n")]
        got = {(int(i), room, name) for i, room, name in re.findall(r'id: (\d+), room: "(\w+)", name: "(\w+)"', block)}
        self.assertEqual(got, {(m["id"], m["room"], m["name"]) for m in hq_team.TEAM})


class Release(unittest.TestCase):
    def test_team_release_is_lossless_and_runs_once(self):
        for f in (server.TEAM_RELEASE_FILE, server.TASKBOARD_ARCHIVE_FILE):
            if os.path.exists(f):
                os.remove(f)
        server.save_taskboard([{"id": f"t{i}", "title": "x", "dept": "ENGINEERING", "status": "IN_PROGRESS"} for i in range(4)])
        server.save_content_queue([{"id": f"e{i}", "dept": "ENGINEERING", "status": "SIAP_DIPAKAI"} for i in range(10)]
                                  + [{"id": f"s{i}", "dept": "SOCIAL", "status": "SIAP_POSTING"} for i in range(8)])
        with open(server.ROSTER_FILE, "w") as f:
            f.write('{"template":"enterprise","agents":null}')
        r = server.apply_team_release()
        self.assertEqual((r["tasksArchived"], r["outputsParked"]), (4, 7))
        q = server.load_content_queue()
        self.assertEqual(len(q), 18)
        self.assertEqual(sum(1 for x in q if x["status"] == "SIAP_POSTING"), 8)
        self.assertEqual(len(server.load_roster()["agents"]), len(hq_team.TEAM))
        self.assertEqual(server.load_autopilot_config()["maxDailyRuns"], 2)
        self.assertIsNone(server.apply_team_release())

    def test_custom_roster_drops_retired_staff(self):
        server.save_roster_data("custom", [{"id": 0, "name": "Nadia", "room": "SOCIAL"}, {"id": 2, "name": "Cleo X", "room": "SOCIAL"}, {"id": 101, "name": "Baru", "room": "GROWTH"}])
        names = [a["name"] for a in server.load_roster()["agents"]]
        self.assertEqual(len(names), len(hq_team.TEAM) + 1)
        self.assertNotIn("Nadia", names)
        self.assertIn("Cleo X", names)
        server.apply_roster_template("inti")


if __name__ == "__main__":
    unittest.main()
