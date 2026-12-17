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

    def test_explicit_gm_pick_and_friday_report(self):
        self.assertEqual(hq_team.pick_pic("ADMIN", "Pegang target order", pic_id=10)["name"], "Raka")
        friday = time.mktime((2026, 12, 18, 10, 0, 0, 0, 0, -1))
        monday = time.mktime((2026, 12, 14, 10, 0, 0, 0, 0, -1))
        self.assertEqual(hq_team.routine_due("ADMIN", [], [], now_ts=friday)[1], hq_team.GM_REPORT_TITLE)
        self.assertNotEqual((hq_team.routine_due("ADMIN", [], [], now_ts=monday) or (None, ""))[1], hq_team.GM_REPORT_TITLE)
        done = [{"dept": "ADMIN", "status": "DONE", "title": hq_team.GM_REPORT_TITLE, "updatedAt": "2026-12-18 11:00:00"}]
        self.assertNotEqual((hq_team.routine_due("ADMIN", [], done, now_ts=friday) or (None, ""))[1], hq_team.GM_REPORT_TITLE)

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
        # di bawah target dan sudah ada tugas berjalan: jangan menumpuk tugas kembar
        q = hq_team.dept_quota("FINANCE", [], active_tasks=1)
        self.assertFalse(q["open"])
        self.assertEqual(q["code"], "target")
        # target tercapai = MINIMUM terpenuhi; kerja lanjutan tetap boleh (digerakkan strategi, bukan angka ini)
        done = [ev("a", 29, dept="FINANCE")]
        q = hq_team.dept_quota("FINANCE", done)
        self.assertTrue(q["open"])
        self.assertEqual(q["code"], "")
        # kerja lanjutan dibatasi paralel agar tidak menumpuk
        q = hq_team.dept_quota("FINANCE", done, active_tasks=hq_team.EXTRA_ACTIVE_LIMIT)
        self.assertFalse(q["open"])
        self.assertEqual(q["code"], "busy")
        # hasil belum terpakai menumpuk: produksi berhenti dulu
        q = hq_team.dept_quota("GROWTH", [], backlog=8)
        self.assertFalse(q["open"])
        self.assertEqual(q["code"], "backlog")
        # revisi/gagal yang belum selesai menumpuk: berhenti dan diagnosis dulu, bukan menambah beban
        few = [ev(f"t{i}", 29, "REVISI", dept="FINANCE") for i in range(hq_team.STUCK_UNRESOLVED_LIMIT - 1)]
        self.assertTrue(hq_team.dept_quota("FINANCE", few)["open"])
        many = [ev(f"t{i}", 29, "REVISI", dept="FINANCE") for i in range(hq_team.STUCK_UNRESOLVED_LIMIT)]
        q = hq_team.dept_quota("FINANCE", many)
        self.assertFalse(q["open"])
        self.assertEqual(q["code"], "stuck")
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
        self.assertEqual((row["Cleo"]["done"], row["Cleo"]["firstPassPct"], row["Cleo"]["used"], row["Cleo"]["rejected"], row["Cleo"]["calls"]), (1, 50, 1, 1, 1))
        self.assertIn("1/4 hasil dipakai (tayang/terbit) · 2 lulus QA", row["Cleo"]["note"])
        self.assertEqual((row["Arka"]["done"], row["Arka"]["waitingCeo"]), (0, 1))
        self.assertEqual((row["Senna"]["done"], row["Senna"]["calls"], row["Senna"]["checked"]), (1, 1, 4))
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
        self.stub("gm_triage_task", lambda *a, **k: None)  # jangan pernah memanggil model sungguhan (kuota) dari tes
        self.stub("run_agent_with_tool_loop", self.fake_agent)
        self.stub("run_agent_llm_unified", lambda *a, **k: ("", "FAKE"))  # permintaan putusan ulang pemeriksa: tanpa model sungguhan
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
        if isinstance(self.pic_reply, list):
            return self.pic_reply.pop(0), "palsu"
        if executed_tools is not None:
            executed_tools.append({"tool": "File Hasil", "source": "CONTENT", "summary": "content-queue/uji/x.md"})
        return self.pic_reply, "palsu"

    def run_task(self, **kw):
        item = {"id": "t1", "title": "Laporan kesehatan keuangan", "dept": "FINANCE", "instruction": "Tulis laporan", **kw}
        server._execute_single_department_project(item)
        return next(t for t in server.load_taskboard() if t["id"] == "t1")

    def test_visible_result_names_task_and_report(self):
        server.save_chat_histories({})
        self.run_task()
        last = server.load_chat_histories()["DEPT_FINANCE"][-1]["text"]
        self.assertIn("Laporan kesehatan keuangan", last)
        self.assertIn("reports/", last)

    def test_no_evidence_wording_is_honest(self):
        server.save_chat_histories({})
        reasons, coords = [], []
        self.stub("gm_triage_task", lambda *a, **k: reasons.append(a[4]) or None)
        self.stub("generate_data_driven_coordination_event", lambda custom_context=None, **k: coords.append(custom_context) or {})
        self.pic_reply = "Rencana kerja panjang tanpa file"
        self.run_task()
        last = server.load_chat_histories()["DEPT_FINANCE"][-1]["text"]
        self.assertNotIn("setelah revisi", last)
        self.assertIn("tidak menyimpan hasil", last)
        self.assertNotIn("setelah revisi", reasons[0])
        self.assertNotIn("sudah tersimpan", coords[0]["fromBubble"])

    def test_revision_round_sends_no_coordination_bubble(self):
        coords = []
        self.stub("generate_data_driven_coordination_event", lambda custom_context=None, **k: coords.append(custom_context) or {})
        self.qa_reply = "[[GATE:REVISI]] angka salah"
        self.run_task()
        self.assertEqual(coords, [])

    def test_pause_before_fix_turn_stops_cleanly(self):
        state = {"paused": False}
        self.stub("_office_paused", lambda: state["paused"])
        def agent(*a, agent_name="", **k):
            self.calls.append(agent_name)
            state["paused"] = True
            return "Rencana kerja panjang tanpa file", "palsu"
        self.stub("run_agent_with_tool_loop", agent)
        t = self.run_task()
        self.assertEqual(t["status"], "TODO")  # dijeda, kembali ke antrean; bukan gagal REVISI
        self.assertEqual(self.calls, ["Tika"])

    def test_pass_uses_one_maker_one_checker(self):
        t = self.run_task()
        self.assertEqual((t["status"], t["picName"], t["checkerName"]), ("DONE", "Tika", "Raka"))
        self.assertEqual(self.calls, ["Tika", "Raka (QA)"])
        self.assertEqual(server.load_performance_log()[0]["result"], "PASS")
        self.assertEqual(len(self.vault), 1)
        self.assertTrue(os.path.exists(os.path.join(server.DATA_DIR, t["artifactFile"])))

    def test_no_evidence_fixed_in_place_without_qa_or_chat(self):
        # Format salah dibetulkan PIC di giliran yang sama; tidak ada pesan setor/tolak di obrolan, tidak ada putaran baru.
        self.stub("gm_triage_task", lambda *a, **k: None)
        self.pic_reply = ["Rencana kerja panjang tanpa file", "✅ File hasil kerja tersimpan: `x`"]
        t = self.run_task()
        self.assertEqual(t["status"], "DONE")
        self.assertEqual(self.calls, ["Tika", "Tika", "Raka (QA)"])

    def test_no_evidence_twice_stops_without_new_round(self):
        self.stub("gm_triage_task", lambda *a, **k: None)
        self.pic_reply = "Rencana kerja panjang tanpa file"
        t = self.run_task()
        self.assertEqual(t["status"], "REVISI")
        self.assertEqual(self.calls, ["Tika", "Tika"])
        self.assertEqual(self.vault, [])

    def test_report_written_without_the_tag_is_still_saved_and_reviewed(self):
        """Pada percobaan ulang, model kadang menulis laporan utuh tetapi lupa tag: simpan, biar pemeriksa yang menilai."""
        self.stub("gm_triage_task", lambda *a, **k: None)
        self.pic_reply = ["Saya akan menghitung dulu.", "# Laporan Diagnostik\n\n" + "Temuan beserta angka dan langkahnya. " * 20]
        t = self.run_task()
        self.assertEqual(t["status"], "DONE")
        self.assertEqual(self.calls, ["Tika", "Tika", "Raka (QA)"])
        saved = [x for x in server.load_content_queue() if x.get("platform") == "file"]
        self.assertEqual(len(saved), 1)
        self.assertTrue(os.path.exists(os.path.join(server.DATA_DIR, saved[0]["file"])))

    def test_revision_round_posts_nothing_to_room_chat(self):
        server.save_chat_histories({})
        self.qa_reply = "[[GATE:REVISI]] angka salah"
        self.run_task()
        self.assertNotIn("DEPT_FINANCE", server.load_chat_histories())
        self.qa_reply = "[[GATE:PASS]] ok"
        server._execute_single_department_project(server.load_taskboard()[0])
        texts = [m["text"] for m in server.load_chat_histories()["DEPT_FINANCE"]]
        self.assertEqual(len(texts), 2)
        self.assertTrue(texts[-1].startswith("Lulus."))

    def test_needs_ceo_stops_without_retry(self):
        self.qa_reply = "[[GATE:BUTUH_CEO]] perlu kunci Midtrans"
        self.assertEqual(self.run_task()["status"], "BUTUH_CEO")
        self.assertEqual(server.dept_quota_status("FINANCE")["passed"], 0)

    def test_stuck_message_names_the_tasks_so_nobody_reads_them_as_broken_products(self):
        for i in range(hq_team.STUCK_UNRESOLVED_LIMIT):
            server.record_performance(f"t{i}", f"Brief tema {i}", "THEMES", hq_team.TEAM_BY_ID[13], hq_team.GM, "REVISI")
        gate = hq_team.dept_quota("THEMES", server.load_performance_log())
        self.assertEqual(gate["code"], "stuck")
        self.assertIn("revisi/gagal belum selesai", gate["reason"])
        self.assertIn("BUKAN produk atau tema yang rusak", gate["reason"])
        self.assertIn("Brief tema 0", gate["reason"])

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
        # target minimum sudah tercapai: GM tetap boleh mendelegasikan kerja lanjutan (strategi yang menentukan)
        self.assertEqual(server._gm_decision_block({"delegateDept": "FINANCE", "taskTitle": "Simulasi kupon"}, "CREATE_AND_EXECUTE"), "")
        # ...tetapi dijaga pengatur laju: terlalu banyak tugas lanjutan berjalan paralel
        busy = [{"id": f"b{i}", "title": f"Tugas berjalan nomor {i} yang topiknya berbeda {i * 104729}", "dept": "FINANCE", "status": "IN_PROGRESS"}
                for i in range(hq_team.EXTRA_ACTIVE_LIMIT)]
        server.save_taskboard(busy)
        self.assertIn("batas paralel", server._gm_decision_block({"delegateDept": "FINANCE", "taskTitle": "Simulasi kupon"}, "CREATE_AND_EXECUTE"))
        server.save_taskboard([{"id": "z", "title": "Paket outreach mitra WO Makassar", "dept": "GROWTH", "status": "REVISI", "updatedAt": time.strftime("%Y-%m-%d")}])
        self.assertIn("mengulang", server._gm_decision_block({"delegateDept": "GROWTH", "taskTitle": "Paket outreach mitra WO Makassar"}, "CREATE_AND_EXECUTE"))

    def test_revision_supersedes_previous_output(self):
        server.save_content_queue([{"id": "q", "dir": "content-queue/uji", "status": "SIAP_DIPAKAI", "dept": "FINANCE"}])
        self.qa_reply = "[[GATE:REVISI]] angka salah"
        self.run_task()
        self.assertEqual(server.load_content_queue()[0]["status"], "ARSIP")

    def test_error_gives_up_after_limit_and_is_recorded(self):
        self.stub("gm_triage_task", lambda *a, **k: None)  # tanpa ini Raka memanggil model sungguhan dan hasil tes bergantung pada jaringan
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
        # Di luar Themes tidak ada tugas karangan sendiri: setelah rutinitas selesai, tim istirahat.
        self.stub("run_agent_llm_unified", lambda *a, **k: ('{"status":"CREATE_TASK","title":"Audit biaya model AI per departemen bulan ini",'
                                                           '"instruction":"Hitung biaya per departemen, beri 3 usulan hemat.","priority":"HIGH"}', "FAKE"))
        server.run_autonomous_department_self_plan("FINANCE")
        self.assertEqual(len(self.calls), 2, "tidak boleh mengarang tugas tambahan")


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

    def test_remotion_reel_rules(self):
        sc = {"chapter": "01 / CERITA", "label": "Momen Resepsi", "headline": "Tawa spontan *meja sahabat*",
              "lead": "Momen hangat tamu di meja resepsi", "accent": "tak lagi terlewat.", "theme": "bugis", "voice": "Momen hangat tamu tak terlewat."}
        r = {"kind": "remotion", "title": "Cerita Resepsi", "kicker": "LUXVITE • CERITA", "ctaHeadline": "Cerita Hari *Bahagiamu*",
             "tags": ["Undangan Digital", "QR Buku Tamu"], "scenes": [sc, sc, sc],
             "caption": "Cerita resepsi hangat dari sudut pandang sahabat.\nCoba demonya: luxvite.id/demo"}
        self.assertEqual(hq_visual.validate_reel(r, self.T, []), [])
        bad_price = {**r, "caption": r["caption"] + " Mulai Rp99 ribu"}
        self.assertIn("harga", " ".join(hq_visual.validate_reel(bad_price, self.T, [])))

    def test_purge_stale_unposted_archives_keeps_posted(self):
        import tempfile, shutil
        tmp = tempfile.mkdtemp(prefix="hq-arch-test-")
        try:
            os.makedirs(os.path.join(tmp, "archive", "2026-11"), exist_ok=True)
            posted_zip = os.path.join(tmp, "archive", "2026-11", "posted.zip")
            rejected_old = os.path.join(tmp, "archive", "2026-11", "rejected.zip")
            arsip_fresh = os.path.join(tmp, "archive", "2026-11", "arsip_fresh.zip")
            for p in (posted_zip, rejected_old, arsip_fresh):
                with open(p, "wb") as f:
                    f.write(b"PKtest")
            old_ts = time.time() - 20 * 86400
            os.utime(posted_zip, (old_ts, old_ts))
            os.utime(rejected_old, (old_ts, old_ts))
            idx = {
                "content-queue/p1": {"itemId": "p1", "reason": "status POSTED", "localZip": "archive/2026-11/posted.zip"},
                "content-queue/r1": {"itemId": "r1", "reason": "status REJECTED", "localZip": "archive/2026-11/rejected.zip"},
                "content-queue/a1": {"itemId": "a1", "reason": "status ARSIP", "localZip": "archive/2026-11/arsip_fresh.zip"},
            }
            q = [
                {"id": "p1", "status": "POSTED"},
                {"id": "r1", "status": "REJECTED"},
                {"id": "a1", "status": "ARSIP"},
            ]
            with _Patch(DATA_DIR=tmp, load_content_queue=lambda: q,
                        _load_archive_index=lambda: idx,
                        _save_archive_index=lambda d: idx.update(d)):
                purged = server.purge_stale_unposted_archives(ttl_days=14)
            self.assertEqual(purged, 1)
            self.assertTrue(os.path.exists(posted_zip))
            self.assertFalse(os.path.exists(rejected_old))
            self.assertTrue(os.path.exists(arsip_fresh))
            self.assertTrue(idx["content-queue/r1"].get("purgedAt"))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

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


class ModelIdsAndAdatResearch(unittest.TestCase):
    """Nama model harus yang dikenal CLI; riset adat satu daerah satu lembar, tidak boleh badai percobaan saat model mati."""

    STALE = ("gemini-4-argon", "gemini-3.8-flash")

    def test_no_stale_model_ids_in_runtime_paths(self):
        src = open(os.path.join(ROOT, "server.py"), encoding="utf-8").read()
        for name in ("THEME_WRITER_MODELS", "THEME_VISION_MODELS"):
            line = next(l for l in src.splitlines() if l.startswith(name))
            for stale in self.STALE:
                self.assertNotIn(stale, line, f"{name} masih memakai {stale}")
        research = src[src.index("def run_theme_research"):src.index("def run_adat_research")]
        for stale in self.STALE:
            self.assertNotIn(f'("{stale}', research)

    def test_adat_slug_and_next_region_skips_done(self):
        self.assertEqual(server._adat_slug("Batak (Toba, Karo, Mandailing)"), "batak-toba-karo-mandailing")
        old = server.ADAT_RESEARCH_DIR
        server.ADAT_RESEARCH_DIR = tempfile.mkdtemp(prefix="adat-")
        try:
            self.assertEqual(server.next_adat_daerah(), "Minangkabau")
            open(os.path.join(server.ADAT_RESEARCH_DIR, "minangkabau.md"), "w").write("x")
            self.assertEqual(server.next_adat_daerah(), "Batak (Toba, Karo, Mandailing)")
            self.assertTrue(server._adat_due() is False)  # lembar baru < 3 hari: belum jatuh tempo
        finally:
            shutil.rmtree(server.ADAT_RESEARCH_DIR, ignore_errors=True)
            server.ADAT_RESEARCH_DIR = old

    def test_existing_adat_sheet_is_not_regenerated(self):
        old = server.ADAT_RESEARCH_DIR
        server.ADAT_RESEARCH_DIR = tempfile.mkdtemp(prefix="adat-")
        called = []
        orig = server._agy_run
        server._agy_run = lambda *a, **k: called.append(1) or ("", "")
        try:
            open(os.path.join(server.ADAT_RESEARCH_DIR, "sunda.md"), "w", encoding="utf-8").write("lembar lama")
            self.assertEqual(server.run_adat_research("Sunda"), "lembar lama")
            self.assertEqual(called, [])
        finally:
            server._agy_run = orig
            shutil.rmtree(server.ADAT_RESEARCH_DIR, ignore_errors=True)
            server.ADAT_RESEARCH_DIR = old

    def test_adat_sheet_without_sources_or_assets_is_rejected(self):
        old = server.ADAT_RESEARCH_DIR
        server.ADAT_RESEARCH_DIR = tempfile.mkdtemp(prefix="adat-")
        orig = server._research_with_tools
        server._research_with_tools = lambda *a, **k: ("## Ringkasan tanpa daftar aset", {"https://a.id/x": {"title": "A", "text": "t"}})
        try:
            with self.assertRaises(RuntimeError):
                server.run_adat_research("Aceh")
            self.assertFalse(os.path.exists(os.path.join(server.ADAT_RESEARCH_DIR, "aceh.md")))
        finally:
            server._research_with_tools = orig
            shutil.rmtree(server.ADAT_RESEARCH_DIR, ignore_errors=True)
            server.ADAT_RESEARCH_DIR = old

    def test_quota_failure_from_runner_pauses_and_cools_down(self):
        err = RuntimeError("Antigravity CLI gagal merespons (gemini-4-neon-high exit 0: Individual quota reached. Resets in 86h).")
        server._MODEL_OUTAGE["until"] = 0.0
        self.assertTrue(server._note_model_outage(err))
        self.assertGreater(server._MODEL_OUTAGE["until"], time.time())
        server._MODEL_OUTAGE["until"] = 0.0
        orig_trend, orig_adat = server.run_theme_research, server._adat_due
        calls = []
        server.run_theme_research = lambda: calls.append(1) or (_ for _ in ()).throw(err)
        server._adat_due = lambda: False
        server._THEME_RESEARCH_STATE.update({"running": True, "lastFail": 0})
        try:
            server._refresh_theme_research_bg()
            self.assertEqual(len(calls), 1)
            self.assertFalse(server._THEME_RESEARCH_STATE["running"])
            self.assertGreater(server._THEME_RESEARCH_STATE["lastFail"], 0)
            server._THEME_RESEARCH_STATE["running"] = True
            server._refresh_theme_research_bg()  # model masih dijeda: tidak boleh mencoba lagi
            self.assertEqual(len(calls), 1)
        finally:
            server.run_theme_research, server._adat_due = orig_trend, orig_adat
            server._MODEL_OUTAGE["until"] = 0.0
            server._THEME_RESEARCH_STATE.update({"running": False, "lastFail": 0})


class CliQuotaGateAndModelSettings(unittest.TestCase):
    def setUp(self):
        self.saved = dict(server._AGY_QUOTA_UNTIL)
        server._AGY_QUOTA_UNTIL.update({"gemini": 0.0, "claude": 0.0})

    def tearDown(self):
        server._AGY_QUOTA_UNTIL.update(self.saved)

    def test_quota_message_sets_bucket_and_wait(self):
        msg = "Individual quota reached. Please upgrade. Resets in 86h17m55s."
        self.assertTrue(server._note_agy_quota("gemini-4-neon-high", msg))
        self.assertAlmostEqual(server._agy_quota_wait("gemini-4-carbon-low"), 86 * 3600 + 17 * 60 + 55, delta=5)
        self.assertEqual(server._agy_quota_wait("claude-sonnet-5-5-high"), 0)  # ember Claude terpisah
        self.assertFalse(server._note_agy_quota("gemini-4-neon-high", "timeout"))

    def test_third_party_quota_goes_to_claude_bucket(self):
        server._note_agy_quota("claude-sonnet-5-5-high", "Third-party quota reached. Resets in 2h0m0s")
        self.assertGreater(server._agy_quota_wait("claude-opus-5-5-low"), 7000)
        self.assertEqual(server._agy_quota_wait("gemini-4-neon-high"), 0)

    def test_gate_skips_cli_without_spawning(self):
        server._AGY_QUOTA_UNTIL["gemini"] = time.time() + 3600
        orig = server.subprocess.run
        server.subprocess.run = lambda *a, **k: self.fail("CLI tidak boleh dipanggil saat kuota habis")
        try:
            with self.assertRaises(RuntimeError) as cm:
                server._agy_run("x", tempfile.gettempdir(), ("gemini-4-neon-high", "gemini-4-carbon-high"), 60)
            self.assertIn("kuota CLI habis", str(cm.exception))
            self.assertTrue(server._note_model_outage(cm.exception))
        finally:
            server.subprocess.run = orig

    def test_dead_models_not_selectable(self):
        names = " ".join(server.MODEL_DISPLAY_TO_AGY_ID).lower()
        for dead in ("argon", "3.8 flash"):
            self.assertNotIn(dead, names)

    def test_configured_cli_model_goes_first(self):
        orig = server._resolve_agent_model_creds
        try:
            server._resolve_agent_model_creds = lambda aid: ("Claude Sonnet 5.5 (High)", "", "")
            self.assertEqual(server._cli_models_for(5, ("gemini-4-neon-high",))[:2], ("claude-sonnet-5-5-high", "gemini-4-neon-high"))
            server._resolve_agent_model_creds = lambda aid: ("ams-hermes", "http://x", "k")
            self.assertEqual(server._cli_models_for(5, ("gemini-4-neon-high",)), ("gemini-4-neon-high",))
        finally:
            server._resolve_agent_model_creds = orig


class WebToolsForEveryModel(unittest.TestCase):
    def test_private_and_local_addresses_are_refused(self):
        import hq_web
        for u in ("http://127.0.0.1:8484/", "http://localhost/", "http://169.254.169.254/latest/meta-data/", "http://10.0.0.5/", "http://192.168.100.83:20128/v1", "file:///etc/passwd", "ftp://x.id/"):
            r = hq_web.fetch(u)
            self.assertFalse(r["ok"], u)
            self.assertIn("publik", r["error"], u)

    def test_html_to_text_drops_scripts_and_keeps_headings(self):
        import hq_web
        title, text = hq_web.html_to_text("<html><head><title>Adat X</title><style>.a{}</style></head><body><script>alert(1)</script><h1>Busana</h1><p>Suntiang emas</p><li>Kain</li></body></html>")
        self.assertEqual(title, "Adat X")
        self.assertIn("## Busana", text)
        self.assertIn("Suntiang emas", text)
        self.assertNotIn("alert", text)

    def test_fetch_pages_through_long_text_and_labels_untrusted(self):
        import hq_web
        body = ("<html><title>T</title><body><p>" + "abc " * 3000 + "</p></body></html>").encode()
        o_open, o_rob = hq_web._open, hq_web._robots_allows
        hq_web._open = lambda *a, **k: ("https://x.id/p", {"Content-Type": "text/html; charset=utf-8", "get": None} and _H({"Content-Type": "text/html; charset=utf-8"}), body, False)
        hq_web._robots_allows = lambda u: True
        o_pub = hq_web.is_public_host
        hq_web.is_public_host = lambda h: True
        try:
            r1 = hq_web.fetch("https://x.id/p", 0, 1000)
            self.assertTrue(r1["ok"])
            self.assertEqual(len(r1["text"]), 1000)
            self.assertEqual(r1["next_index"], 1000)
            self.assertIn("tidak tepercaya", r1["note"])
            r2 = hq_web.fetch("https://x.id/p", 1000, 20000)
            self.assertEqual(r2["start_index"], 1000)
        finally:
            hq_web._open, hq_web._robots_allows, hq_web.is_public_host = o_open, o_rob, o_pub

    def test_search_result_parsers(self):
        import base64
        import hq_web
        enc = base64.urlsafe_b64encode(b"https://contoh.id/tema").decode().rstrip("=")
        bing = f'<li class="b_algo" iid=1><h2><a href="https://www.bing.com/ck/a?!&amp;u=a1{enc}&amp;ntb=1">Tema <b>Minang</b></a></h2><p>Ringkasan</p></li>'
        self.assertEqual(hq_web.parse_bing(bing), [{"title": "Tema Minang", "url": "https://contoh.id/tema", "snippet": "Ringkasan"}])
        ddg = '<a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fb.id%2Fx&amp;rut=1">B</a><a class="result__snippet" href="#">cuplikan</a>'
        self.assertEqual(hq_web.parse_ddg(ddg)[0]["url"], "https://b.id/x")

    def test_verified_sources_replace_model_written_list(self):
        report = "## Sumber\n- https://karangan.id/palsu\n\n## Ringkasan\nisi\n"
        out = server._with_verified_sources(report, {"https://asli.id/a": {"title": "Asli", "text": "x"}})
        self.assertIn("https://asli.id/a", out)
        self.assertNotIn("karangan", out)
        self.assertIn("## Ringkasan", out)

    def test_research_loop_runs_tools_for_any_model_and_requires_pages(self):
        import hq_web
        replies = iter([
            '[[TOOL_CALL:{"source":"web","action":"search","query":"adat sunda","scope":"wiki"}]]',
            '[[TOOL_CALL:{"source":"web","action":"fetch","url":"https://a.id/1"}]][[TOOL_CALL:{"source":"web","action":"fetch","url":"https://a.id/2"}]]',
            '[[TOOL_CALL:{"source":"web","action":"fetch","url":"https://a.id/3"}]]',
            "## Laporan final tanpa tag",
        ])
        seen_prompts = []
        o_llm, o_search, o_fetch, o_res = server.run_agent_llm_unified, hq_web.search, hq_web.fetch, server._resolve_agent_model_creds
        server.run_agent_llm_unified = lambda mid, ep, key, sysm, hist, prompt, **k: (seen_prompts.append((mid, prompt)) or next(replies), "fake")
        hq_web.search = lambda q, *a, **k: {"ok": True, "results": [{"title": "t", "url": "https://a.id/1", "snippet": "s"}]}
        hq_web.fetch = lambda url, *a, **k: {"ok": True, "url": url, "title": f"Judul {url[-1]}", "text": "isi halaman"}
        server._resolve_agent_model_creds = lambda aid: ("ams-hermes", "http://x", "k")
        try:
            text, fetched = server._research_with_tools(5, "Bima", "Tugas", min_fetched=3)
            self.assertEqual(text, "## Laporan final tanpa tag")
            self.assertEqual(sorted(fetched), ["https://a.id/1", "https://a.id/2", "https://a.id/3"])
            self.assertTrue(all(m == "ams-hermes" for m, _ in seen_prompts))  # model dari Pengaturan, bukan CLI tetap
            self.assertIn("HASIL ALAT HQ", seen_prompts[1][1])
            replies = iter(["## Langsung final tanpa membuka halaman"] * 6)
            with self.assertRaises(RuntimeError):
                server._research_with_tools(5, "Bima", "Tugas", min_fetched=3)
            # model menulis final terlalu cepat lalu patuh setelah ditegur
            replies = iter(["## final dini",
                            '[[TOOL_CALL:{"source":"web","action":"fetch","url":"https://a.id/1"}]][[TOOL_CALL:{"source":"web","action":"fetch","url":"https://a.id/2"}]][[TOOL_CALL:{"source":"web","action":"fetch","url":"https://a.id/3"}]]',
                            "## final benar"])
            text, fetched = server._research_with_tools(5, "Bima", "Tugas", min_fetched=3)
            self.assertEqual((text, len(fetched)), ("## final benar", 3))
            self.assertIn("BELUM BOLEH", seen_prompts[-2][1])
            # time out sesaat dicoba ulang, bukan menggagalkan seluruh riset
            server.RESEARCH_LLM_RETRY_WAIT_SEC = 0
            calls = {"n": 0}
            def flaky(*a, **k):
                calls["n"] += 1
                if calls["n"] == 1:
                    raise RuntimeError("Timeout: Model 'ams-hermes' tidak merespons")
                return ('[[TOOL_CALL:{"source":"web","action":"fetch","url":"https://a.id/1"}]]' if calls["n"] == 2 else "## selesai"), "fake"
            server.run_agent_llm_unified = flaky
            text, fetched = server._research_with_tools(5, "Bima", "Tugas", min_fetched=1)
            self.assertEqual(text, "## selesai")
        finally:
            server.run_agent_llm_unified, hq_web.search, hq_web.fetch, server._resolve_agent_model_creds = o_llm, o_search, o_fetch, o_res


class _H(dict):
    def get(self, k, d=None):
        return super().get(k, d)


class SkillFilesStayCurrent(unittest.TestCase):
    """Skill harus valid dan hanya menugaskan staf yang masih ada (skill lama pernah menyebut tim 18 orang)."""

    def test_every_skill_has_frontmatter_and_valid_agents(self):
        sdir = os.path.join(ROOT, "skills")
        if not os.path.isdir(sdir):
            self.skipTest("folder skills tidak ada di lingkungan ini")
        import json as _json
        for d in sorted(os.listdir(sdir)):
            md = os.path.join(sdir, d, "SKILL.md")
            if not os.path.isfile(md):
                continue
            with open(md, encoding="utf-8") as f:
                text = f.read()
            self.assertTrue(re.match(r"^---\n(?:[\s\S]*?\n)?name:[\s\S]*?\n---\n", text), f"{d}: frontmatter rusak")
            meta_path = os.path.join(sdir, d, "meta.json")
            if os.path.isfile(meta_path):
                with open(meta_path, encoding="utf-8") as f:
                    meta = _json.load(f)
                for aid in meta.get("agentIds") or []:
                    self.assertIn(int(aid), hq_team.TEAM_BY_ID, f"{d}: staf #{aid} sudah tidak ada")

    def test_instagram_ops_never_claims_auto_posting(self):
        md = os.path.join(ROOT, "skills", "luxvite-instagram-ops", "SKILL.md")
        if not os.path.isfile(md):
            self.skipTest("skill belum ada")
        with open(md, encoding="utf-8") as f:
            self.assertIn("Siap posting", f.read())


class MemoryVaultIndexAndCapture(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.tmp, "deliverables"))
        with open(os.path.join(self.tmp, "00-INDEX.md"), "w", encoding="utf-8") as f:
            f.write("# Peta\n\n## \U0001F3DB Pakem\n- " + "A" * 100 + "\n\n## \U0001F5FA Jaringan\n" + "- x\n" * 900 + "\n## \u26A1 Keputusan Terbaru\n- KEPUTUSAN-BARU-1\n")
        with open(os.path.join(self.tmp, "deliverables", "20261201-panduan-meta-graph-api.md"), "w", encoding="utf-8") as f:
            f.write('---\ntitle: "Panduan Meta Graph API autopost"\n---\n# isi panduan graph api')
        self._orig = server.ensure_obsidian_vault_seeded
        server.ensure_obsidian_vault_seeded = lambda force_sync=False: self.tmp
        server._MEM_DELIV_CACHE.update({"stamp": None, "rows": []})

    def tearDown(self):
        server.ensure_obsidian_vault_seeded = self._orig

    def test_recent_decisions_not_cut_off_by_long_index(self):
        ctx, _ = server.build_obsidian_memory_context(room="", is_townhall=True)
        self.assertIn("KEPUTUSAN-BARU-1", ctx)

    def test_only_relevant_note_is_pulled(self):
        _, n1 = server.build_obsidian_memory_context(room="", user_prompt="setup meta graph api autopost")
        _, n2 = server.build_obsidian_memory_context(room="", user_prompt="warna palet tema pernikahan")
        self.assertIn("deliverables/20261201-panduan-meta-graph-api.md", n1)
        self.assertFalse(any(n.startswith("deliverables/") for n in n2))

    def test_ceo_rule_saved_once_and_injected(self):
        r = "Mulai sekarang semua caption wajib memakai bahasa santai sopan."
        self.assertTrue(server.capture_ceo_standing_rule(r, room="SOCIAL"))
        self.assertEqual(server.capture_ceo_standing_rule(r, room="SOCIAL"), "")
        self.assertEqual(server.capture_ceo_standing_rule("Tolong buatkan carousel hari ini?", room="SOCIAL"), "")
        for biasa in ("Buatkan carousel wajib dengan tema Minang untuk minggu depan.",
                      "Prioritas kita sekarang adalah konten Reels yang pendek.",
                      "Tolong cek standar kualitas gambar di draf tadi."):
            self.assertEqual(server.capture_ceo_standing_rule(biasa, room="SOCIAL"), "", biasa)
        self.assertTrue(server.capture_ceo_standing_rule("Catat ya: harga paket selalu dicek dari FAKTA LIVE sebelum dipublikasikan.", room="SOCIAL"))
        ctx, _ = server.build_obsidian_memory_context(room="SOCIAL")
        self.assertIn("bahasa santai sopan", ctx)


class AgentDrivenMemory(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = tempfile.mkdtemp()
        self._orig = server.ensure_obsidian_vault_seeded
        server.ensure_obsidian_vault_seeded = lambda force_sync=False: self.tmp

    def tearDown(self):
        server.ensure_obsidian_vault_seeded = self._orig

    def test_saves_durable_fact_once_and_injects_it(self):
        ok, _ = server.agent_memory_save("CEO memutuskan posting Instagram dilakukan manual sampai Page Meta berhasil dibuat.", "keputusan", room="SOCIAL", agent_name="Senna")
        self.assertTrue(ok)
        ok2, msg2 = server.agent_memory_save("CEO memutuskan posting Instagram dilakukan manual sampai Page Meta berhasil dibuat ya.", "keputusan")
        self.assertFalse(ok2)
        self.assertIn("Sudah tercatat", msg2)
        ctx, notes = server.build_obsidian_memory_context(room="SOCIAL")
        self.assertIn("posting Instagram dilakukan manual", ctx)
        self.assertIn("INGATAN.md", notes)

    def test_rejects_chatter_status_secrets_and_bad_kind(self):
        bad = [
            ("Halo", "keputusan"),
            ("Sedang mengerjakan carousel minggu kedua untuk Instagram.", "pelajaran"),
            ("API key Meta adalah sk-abcdef123456 untuk akun utama.", "fakta-bisnis"),
            ("Ini fakta yang cukup panjang tetapi jenisnya tidak dikenal.", "ngobrol"),
            ("x" * 300, "keputusan"),
        ]
        for text, kind in bad:
            ok, _ = server.agent_memory_save(text, kind)
            self.assertFalse(ok, text[:30])
        self.assertEqual(server._agent_mem_lines(self.tmp), [])

    def test_forget_requires_single_match_and_archives(self):
        server.agent_memory_save("Harga paket Serenade selalu diambil dari FAKTA LIVE, bukan dari ingatan.", "pelajaran")
        server.agent_memory_save("Tema adat hanya dirilis setelah lembar adat diverifikasi orang budayanya.", "keputusan")
        ok, msg = server.agent_memory_forget("tema")
        self.assertFalse(ok)
        ok, _ = server.agent_memory_forget("lembar adat diverifikasi")
        self.assertTrue(ok)
        self.assertEqual(len(server._agent_mem_lines(self.tmp)), 1)

    def test_long_memory_injects_only_relevant_and_newest(self):
        words = ["alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf", "hotel", "india", "juliet",
                 "kilo", "lima", "mike", "november", "oscar", "papa", "quebec", "romeo", "sierra", "tango"]
        for i, w in enumerate(words):
            ok, msg = server.agent_memory_save(f"{w} {words[(i+7) % 20]}{i} {words[(i+13) % 20]}{i*3} {w[::-1]}{i}z {words[(i+3) % 20]}q{i}", "fakta-bisnis")
            self.assertTrue(ok, msg)
        blk = server._agent_memory_block(self.tmp, "bahas fakta quebec")
        self.assertIn("quebec", blk)
        self.assertLess(len(blk.splitlines()), 13)


class UiGlobalsStayDeclared(unittest.TestCase):
    def test_index_declares_shared_state_once(self):
        with open(os.path.join(ROOT, "index.html"), encoding="utf-8") as f:
            html = f.read()
        for name in ("summonedInCeoOfficeIds", "summonedWithCeoId", "agentChatHistories"):
            n = len(re.findall(r"\b(?:const|let|var)\s+%s\b" % name, html))
            self.assertEqual(n, 1, f"{name} harus dideklarasikan tepat sekali (ditemukan {n}); halaman jadi hitam bila hilang")


class QuietFallbackInChat(unittest.TestCase):
    def test_fallback_switch_is_silent_and_success_returns_reply(self):
        toasts = []
        orig = (server._run_single_llm_provider, server.bump_world_chat_version, server._resolve_fallback_model_for_agent,
                server._resolve_model_creds_by_id, server.record_model_health_event)

        def fake_provider(model_id, *a, **k):
            if model_id == "utama":
                raise RuntimeError("Antigravity CLI gagal merespons (kuota habis)")
            return "jawaban dari cadangan", "FAKE"
        server._run_single_llm_provider = fake_provider
        server.bump_world_chat_version = lambda *a, **k: toasts.append(k.get("toast_msg"))
        server._resolve_fallback_model_for_agent = lambda *a, **k: "cadangan"
        server._resolve_model_creds_by_id = lambda m: ("", "")
        server.record_model_health_event = lambda *a, **k: None
        try:
            reply, _ = server.run_agent_llm_unified("utama", "", "", "sys", [], "halo", agent_id=17)
        finally:
            (server._run_single_llm_provider, server.bump_world_chat_version, server._resolve_fallback_model_for_agent,
             server._resolve_model_creds_by_id, server.record_model_health_event) = orig
        self.assertEqual(reply, "jawaban dari cadangan")
        self.assertEqual([t for t in toasts if t], [], "pengalihan fallback tidak boleh memunculkan toast teknis")

    def test_chat_error_text_has_no_technical_words(self):
        low = server.CHAT_MODEL_DOWN_TEXT.lower()
        for w in ("model utama", "fallback", "cli", "kuota", "timeout", "antigravity"):
            self.assertNotIn(w, low)


class _Patch:
    """Ganti atribut server sementara."""
    def __init__(self, **kw):
        self.kw, self.old = kw, {}
    def __enter__(self):
        for k, v in self.kw.items():
            self.old[k] = getattr(server, k)
            setattr(server, k, v)
        return self
    def __exit__(self, *a):
        for k, v in self.old.items():
            setattr(server, k, v)


class TeamDiscussionAndVisibleChat(unittest.TestCase):
    def setUp(self):
        import tempfile, json as _j
        self.tmp = tempfile.mkdtemp()
        self.chat = os.path.join(self.tmp, "chat.json")
        with open(self.chat, "w") as f:
            _j.dump({}, f)
        self.tb = []
        self.p = _Patch(CHAT_HISTORY_FILE=self.chat, bump_world_chat_version=lambda *a, **k: None,
                        ensure_obsidian_vault_seeded=lambda force_sync=False: self.tmp,
                        load_taskboard=lambda: self.tb, save_taskboard=lambda tb: None,
                        build_dynamic_mcp_context_with_trace=lambda *a, **k: ("DATA LIVE: katalog tema", []))
        self.p.__enter__()

    def tearDown(self):
        self.p.__exit__()

    def test_ask_colleague_uses_colleague_model_and_posts_both_messages(self):
        seen = {}
        def fake_llm(mid, ep, key, sys_p, hist, prompt, **k):
            seen.update(agent_id=k.get("agent_id"), sys=sys_p)
            return "Pakai motif rumah gadang dan palet merah-emas; tema Minang sudah ada di katalog.", "FAKE"
        with _Patch(run_agent_llm_unified=fake_llm, _resolve_agent_model_creds=lambda aid: (f"model-{aid}", "", "")):
            ok, ans = server.team_ask_colleague(2, "Cleo", "SOCIAL", "Bima", "Elemen visual apa yang wajib ada untuk carousel tema Minang?")
        self.assertTrue(ok)
        self.assertEqual(seen["agent_id"], 5)
        self.assertIn("Bima", seen["sys"])
        hist = server.load_chat_histories()
        social = [m["text"] for m in hist.get("DEPT_SOCIAL", [])]
        self.assertTrue(any("@Bima" in t for t in social))
        self.assertTrue(any("rumah gadang" in t for t in social))
        self.assertTrue(any("rumah gadang" in m["text"] for m in hist.get("DEPT_THEMES", [])))

    def test_ask_rejects_unknown_self_and_vague(self):
        self.assertFalse(server.team_ask_colleague(2, "Cleo", "SOCIAL", "Kael", "pertanyaan yang cukup panjang ya")[0])
        self.assertFalse(server.team_ask_colleague(2, "Cleo", "SOCIAL", "Cleo", "pertanyaan yang cukup panjang ya")[0])
        self.assertFalse(server.team_ask_colleague(2, "Cleo", "SOCIAL", "Bima", "tema?")[0])

    def test_propose_creates_task_once_and_announces(self):
        with _Patch(dept_quota_status=lambda d, tb=None: {"open": True, "reason": ""}):
            ok, _ = server.team_propose_work(2, "Cleo", "SOCIAL", "THEMES", "Draf tema adat Minang", "Carousel Minang butuh tema nyata di katalog agar bisa dipamerkan; hasil: satu draf tema.")
            self.assertTrue(ok)
            self.assertEqual(self.tb[0]["dept"], "THEMES")
            self.assertEqual(self.tb[0]["proposedBy"], "Cleo")
            ok2, msg2 = server.team_propose_work(2, "Cleo", "SOCIAL", "THEMES", "Draf tema adat Minang", "Carousel Minang butuh tema nyata di katalog agar bisa dipamerkan; hasil: satu draf tema.")
            self.assertFalse(ok2)
        self.assertTrue(any("Draf tema adat Minang" in m["text"] for m in server.load_chat_histories().get("DEPT_THEMES", [])))

    # --- Usulan lintas departemen tidak boleh macet oleh kuota hasil mingguan, dan tidak menyuruh staf mengadu ke CEO ---
    _LONG = "Butuh patch kecil agar voiceover jalan sebelum tayang; hasil: patch + catatan uji."

    def test_propose_ignores_weekly_target_quota(self):
        closed = {"open": False, "code": "target", "passed": 1, "target": 1, "reason": "target minggu ini terpenuhi (1/1)"}
        with _Patch(dept_quota_status=lambda d, tb=None: closed):
            ok, msg = server.team_propose_work(2, "Cleo", "SOCIAL", "ENGINEERING", "Patch reel.js voiceover Edge TTS", self._LONG)
        self.assertTrue(ok, msg)
        self.assertEqual(self.tb[0]["dept"], "ENGINEERING")

    def test_propose_ignores_weekly_attempt_cap(self):
        closed = {"open": False, "code": "attempts", "reason": "batas percobaan mingguan tercapai; menunggu arahan CEO"}
        with _Patch(dept_quota_status=lambda d, tb=None: closed):
            ok, msg = server.team_propose_work(2, "Cleo", "SOCIAL", "ENGINEERING", "Patch reel.js voiceover Edge TTS", self._LONG)
        self.assertTrue(ok, msg)

    def test_propose_still_blocked_by_unused_output_backlog_and_never_points_to_ceo(self):
        closed = {"open": False, "code": "backlog", "reason": "14 hasil belum dipakai (batas 14)"}
        with _Patch(dept_quota_status=lambda d, tb=None: closed):
            ok, msg = server.team_propose_work(2, "Cleo", "THEMES", "SOCIAL", "Carousel tambahan adat Bugis", self._LONG)
        self.assertFalse(ok)
        self.assertNotIn("CEO", msg)

    def test_propose_queue_cap_names_the_department_head_not_ceo(self):
        for i in range(server.TEAM_PROPOSAL_QUEUE_CAP):
            self.tb.append({"id": f"p{i}", "title": f"Usulan antrean nomor {i} berbeda jauh topiknya {i * 7919}", "dept": "ENGINEERING",
                            "status": "TODO", "taskType": "team_proposal"})
        with _Patch(dept_quota_status=lambda d, tb=None: {"open": True, "code": "", "reason": ""}):
            ok, msg = server.team_propose_work(2, "Cleo", "SOCIAL", "ENGINEERING", "Patch reel.js voiceover Edge TTS", self._LONG)
        self.assertFalse(ok)
        self.assertNotIn("CEO", msg)
        self.assertIn(server.DEPT_SQUADS["ENGINEERING"]["manager"]["name"], msg)

    def test_tool_loop_limits_team_asks_per_turn(self):
        calls = []
        script = ['x ' + ''.join('[[TOOL_CALL:{"source":"team","action":"ask","to":"Bima","question":"pertanyaan nomor %d yang cukup panjang"}]]' % i for i in range(server.TEAM_ASK_MAX_PER_TURN + 2)), "selesai"]
        def fake_unified(*a, **k):
            calls.append(1)
            return script[min(len(calls) - 1, 1)], "FAKE"
        asked = []
        with _Patch(run_agent_llm_unified=fake_unified, team_ask_colleague=lambda *a: (asked.append(a) or (True, "jawab"))):
            ex = []
            server.run_agent_with_tool_loop("m", "", "", "s", [], "p", executed_tools=ex, room="SOCIAL", agent_id=2, agent_name="Cleo")
        self.assertEqual(len(asked), server.TEAM_ASK_MAX_PER_TURN)
        self.assertTrue(any(f"maksimal {server.TEAM_ASK_MAX_PER_TURN}" in t["summary"] for t in ex if t["source"] == "TEAM"))

    def test_browser_save_keeps_server_posted_messages(self):
        server.post_room_chat("SOCIAL", {"id": 17, "name": "Senna", "role": "Lead"}, "catatan pemeriksa asli")
        server.merge_client_chat_histories({"DEPT_SOCIAL": [{"sender": "CEO", "isCEO": True, "text": "halo"}], "10": []})
        texts = [m["text"] for m in server.load_chat_histories()["DEPT_SOCIAL"]]
        self.assertIn("halo", texts)
        self.assertIn("catatan pemeriksa asli", texts)

    def test_stale_tab_does_not_erase_ceo_message(self):
        server.merge_client_chat_histories({"TOWNHALL": [{"id": "cli_1", "isCEO": True, "text": "lama"},
                                                         {"id": "cli_2", "isCEO": True, "text": "pesan baru CEO"}]})
        server.merge_client_chat_histories({"TOWNHALL": [{"id": "cli_1", "isCEO": True, "text": "lama"}]})
        texts = [m["text"] for m in server.load_chat_histories()["TOWNHALL"]]
        self.assertEqual(texts, ["lama", "pesan baru CEO"])

    def test_room_chat_answers_with_one_person_briefly(self):
        rules = server.room_chat_reply_rules("[[SPEAKER: Raka]] atau [[SPEAKER: Senna]]", "Raka")
        self.assertIn("SATU orang", rules)
        self.assertIn("120 kata", rules)
        self.assertIn("jangan memerankan rekan", rules)
        self.assertNotIn("2 sampai 3", rules)
        src = open(server.__file__, encoding="utf-8").read()
        for old in ("Hadirkan 2 sampai 3", "HANYA 2 atau maksimal 3"):
            self.assertNotIn(old, src)

    def test_confirmation_question_only_for_real_decisions(self):
        self.assertIn("hanya bila", server.CHAT_APPROVAL_RULE)
        src = open(server.__file__, encoding="utf-8").read()
        self.assertNotIn("WAJIB tutup pesan terakhir dengan pertanyaan konfirmasi", src)
        self.assertNotIn("WAJIB tutup jawabanmu dengan pertanyaan konfirmasi", src)

    def test_chat_ui_hides_team_activity_by_default(self):
        html = open(os.path.join(os.path.dirname(server.__file__), "index.html"), encoding="utf-8").read()
        self.assertIn("function isTeamActivity(", html)
        self.assertIn("toggleTeamActivity()", html)
        self.assertIn('"review_pass", "review_ceo"', html)
        self.assertIn(".filter(x => !isTeamActivity(x))", html)  # log kerja tidak ikut dikirim ke model sebagai riwayat obrolan

    def test_waiting_placeholders_never_stored(self):
        # "Menyiapkan jawaban..." yang tersimpan membuat penggabungan di browser membuang pesan CEO berikutnya.
        server.merge_client_chat_histories({"TOWNHALL": [
            {"id": "cli_1", "isCEO": True, "text": "halo"},
            {"id": "cli_2", "isCEO": False, "text": "Menyiapkan jawaban..."},
            {"id": "cli_3", "isCEO": False, "transient": True, "text": "⏳ Memindai lampiran gambar/file dan menyusun analisis..."},
            {"id": "cli_4", "isCEO": False, "text": "Halo Bos"}]})
        texts = [m["text"] for m in server.load_chat_histories()["TOWNHALL"]]
        self.assertEqual(texts, ["halo", "Halo Bos"])

    def test_old_stored_placeholders_are_cleaned(self):
        server.save_chat_histories({"DEPT_THEMES": [{"id": "s1", "isCEO": False, "text": "Menyiapkan jawaban..."},
                                                    {"id": "s2", "isCEO": False, "text": "isi asli"}]})
        server.merge_client_chat_histories({})
        self.assertEqual([m["text"] for m in server.load_chat_histories()["DEPT_THEMES"]], ["isi asli"])

    def test_chat_ui_removes_placeholder_by_id_not_last_message(self):
        html = open(os.path.join(os.path.dirname(server.__file__), "index.html"), encoding="utf-8").read()
        self.assertNotIn("agentChatHistories[historyKey].pop()", html)
        self.assertIn("removeChatPlaceholder(historyKey", html)
        self.assertIn("transient: true", html)

    def test_reset_clears_room_on_purpose(self):
        server.merge_client_chat_histories({"TOWNHALL": [{"id": "cli_1", "isCEO": True, "text": "hapus aku"}]})
        server.post_room_chat("TOWNHALL", {"id": 10, "name": "Raka", "role": "GM"}, "balasan")
        server.merge_client_chat_histories({}, cleared=["TOWNHALL"])
        self.assertNotIn("TOWNHALL", server.load_chat_histories())

    def test_townhall_posts_go_to_meeting_room(self):
        server.post_room_chat("TOWNHALL", {"id": 10, "name": "Raka", "role": "GM"}, "Rapat dimulai")
        self.assertEqual(server.load_chat_histories()["TOWNHALL"][-1]["text"], "Rapat dimulai")


class GmTriageAndOutage(unittest.TestCase):
    def setUp(self):
        import tempfile, json as _j
        self.tmp = tempfile.mkdtemp()
        self.chat = os.path.join(self.tmp, "chat.json")
        with open(self.chat, "w") as f:
            _j.dump({}, f)
        self.p = _Patch(CHAT_HISTORY_FILE=self.chat, bump_world_chat_version=lambda *a, **k: None,
                        _resolve_agent_model_creds=lambda aid: ("m", "", ""))
        self.p.__enter__()
        self.item = {"id": "t1", "title": "Carousel tema Minang", "instruction": "Buat carousel"}
        self.sq = server.DEPT_SQUADS["SOCIAL"]

    def tearDown(self):
        self.p.__exit__()

    def _run(self, raw):
        with _Patch(run_agent_llm_unified=lambda *a, **k: (raw, "FAKE")):
            return server.gm_triage_task(self.item, "SOCIAL", self.sq["staff"][0], self.sq["manager"], "belum lulus", "hasil", "kurang data")

    def test_retry_gives_new_instruction(self):
        f = self._run('{"decision":"RETRY","instruction":"Pakai foto tema Minang dari katalog","note":"coba lagi"}')
        self.assertEqual(f["status"], "TODO")
        self.assertIn("[ARAHAN RAKA]", f["instruction"])
        self.assertEqual(f["triaged"], 1)

    def test_reassign_moves_to_teammate(self):
        f = self._run('{"decision":"REASSIGN","assignTo":"Arka","instruction":"ambil alih","note":"Arka lebih cocok"}')
        self.assertEqual(f["status"], "TODO")
        self.assertEqual(f["picId"], 1)
        self.assertIn("@Arka", server.load_chat_histories()["DEPT_SOCIAL"][-1]["text"])

    def test_escalate_only_then_goes_to_ceo(self):
        self.assertEqual(self._run('{"decision":"ESCALATE","instruction":"Perlu izin harga promo"}')["status"], "BUTUH_CEO")

    def test_garbage_or_unreachable_falls_back(self):
        self.assertIsNone(self._run("tidak tahu"))
        def boom(*a, **k):
            raise RuntimeError("down")
        with _Patch(run_agent_llm_unified=boom):
            self.assertIsNone(server.gm_triage_task(self.item, "SOCIAL", self.sq["staff"][0], self.sq["manager"], "x"))

    def test_outage_waits_for_quota_reset_but_not_for_slow_router(self):
        server._note_model_outage(RuntimeError("Antigravity CLI (gemini-4-neon-high) gagal merespons (kuota CLI gemini habis, pulih sekitar 2 jam 0 menit)."))
        self.assertGreater(server._MODEL_OUTAGE["until"] - time.time(), 7000)
        server._note_model_outage(RuntimeError("Model utama (x) gagal: Antigravity CLI (g) gagal merespons (kuota CLI gemini habis, pulih sekitar 80 jam 0 menit). | Model Fallback (ams-hermes) juga gagal: Timeout: Model 'ams-hermes' tidak merespons dari http://r"))
        self.assertLess(server._MODEL_OUTAGE["until"] - time.time(), 700)
        server._MODEL_OUTAGE["until"] = 0

    def test_quota_gated_cli_model_not_picked_as_fallback(self):
        server._AGY_QUOTA_UNTIL["claude"] = time.time() + 3600
        server._AGY_QUOTA_UNTIL["gemini"] = time.time() + 3600
        try:
            fb = server._resolve_fallback_model_for_agent(10, "Gemini 4 Neon (High)", "Claude Opus 5.5 (Low)")
            self.assertNotEqual(fb, "Claude Opus 5.5 (Low)")
            self.assertFalse(str(fb).lower().startswith(("claude", "gemini")), fb)
        finally:
            server._AGY_QUOTA_UNTIL["claude"] = 0
            server._AGY_QUOTA_UNTIL["gemini"] = 0


class StaffCalledMeeting(unittest.TestCase):
    def setUp(self):
        import tempfile, json as _j
        self.tmp = tempfile.mkdtemp()
        self.chat = os.path.join(self.tmp, "chat.json")
        with open(self.chat, "w") as f:
            _j.dump({}, f)
        self.finished = []
        self.p = _Patch(CHAT_HISTORY_FILE=self.chat, bump_world_chat_version=lambda *a, **k: None,
                        ensure_obsidian_vault_seeded=lambda force_sync=False: self.tmp,
                        _resolve_agent_model_creds=lambda aid: ("m", "", ""), set_agents_busy=lambda *a, **k: None,
                        update_world_state=lambda *a, **k: None, load_world_state=lambda: {},
                        run_agent_llm_unified=lambda *a, **k: ("Tim kami buat paket promo mitra WO minggu ini; butuh data harga dari Finance.", "FAKE"),
                        finish_meeting_and_execute_tasks=lambda d: (self.finished.append(d) or {"createdTasks": [{"title": "Paket promo mitra WO"}]}))
        self.p.__enter__()
        server._STAFF_MEETING_STATE.update(last=0.0, date="", count=0)

    def tearDown(self):
        self.p.__exit__()
        server._STAFF_MEETING_STATE.update(last=0.0, date="", count=0)

    def test_finance_calls_meeting_and_it_produces_tasks_and_transcript(self):
        brief = "Pendapatan minggu ini turun dibanding minggu lalu dan pesanan paket Symphony berkurang; butuh strategi penjualan."
        with _Patch(threading=type("T", (), {"Thread": lambda *a, **k: type("X", (), {"start": lambda s: server.run_staff_called_meeting(*k["args"])})()})):
            ok, msg = server.team_call_meeting(29, "Tika", "FINANCE", "Pendapatan turun minggu ini", ["GROWTH", "SOCIAL"], brief)
        self.assertTrue(ok, msg)
        self.assertEqual(len(self.finished), 1)
        self.assertIn("Rapat Strategi", self.finished[0]["meetingTitle"])
        town = [m["text"] for m in server.load_chat_histories()["TOWNHALL"]]
        self.assertTrue(town[0].startswith("Saya panggil rapat"))
        self.assertTrue(any("[GROWTH]" in t for t in town))
        self.assertTrue(town[-1].startswith("Keputusan:"))

    def test_cooldown_and_validation(self):
        self.assertFalse(server.team_call_meeting(29, "Tika", "FINANCE", "Turun", ["GROWTH"], "pendek")[0])
        self.assertFalse(server.team_call_meeting(29, "Tika", "FINANCE", "Pendapatan turun minggu ini", ["FINANCE"], "x" * 50)[0])
        server._STAFF_MEETING_STATE.update(last=time.time(), date=time.strftime("%Y-%m-%d"), count=1)
        ok, msg = server.team_call_meeting(29, "Tika", "FINANCE", "Pendapatan turun minggu ini", ["GROWTH"], "x" * 50)
        self.assertFalse(ok)
        self.assertIn("jeda 3 jam", msg)


class MeetingMemoryAndAutonomyRules(unittest.TestCase):
    def test_meeting_result_goes_to_townhall_memory(self):
        import tempfile
        tmp = tempfile.mkdtemp()
        with open(os.path.join(tmp, "TOWNHALL-DECISIONS.md"), "w", encoding="utf-8") as f:
            f.write("# Memori\n\n## \U0001F4CC Keputusan Lintas-Departemen (Rapat & CEO)\n- lama\n")
        with _Patch(ensure_obsidian_vault_seeded=lambda force_sync=False: tmp):
            server.record_meeting_to_townhall_memory("Rapat Strategi: Pendapatan turun", "Fokus paket Symphony lewat mitra WO.",
                                                     [{"dept": "GROWTH", "agentName": "Aldo", "title": "Paket promo mitra WO"}])
        md = open(os.path.join(tmp, "TOWNHALL-DECISIONS.md"), encoding="utf-8").read()
        self.assertIn("Rapat Strategi: Pendapatan turun", md)
        self.assertIn("GROWTH (Aldo): Paket promo mitra WO", md)
        self.assertLess(md.index("Rapat Strategi"), md.index("- lama"))

    def test_memory_notes_no_longer_require_ceo_approval_for_everything(self):
        for name in os.listdir(os.path.join(ROOT, "memory")):
            if name.endswith(".md"):
                with open(os.path.join(ROOT, "memory", name), encoding="utf-8") as f:
                    t = f.read()
                self.assertNotIn("memastikan persetujuan sebelum eksekusi", t, name)
                self.assertNotIn("wajib dikonfirmasi ke CEO terlebih dahulu", t, name)
        with open(os.path.join(ROOT, "server.py"), encoding="utf-8") as f:
            src = f.read()
        self.assertNotIn("wajib dikonfirmasi ke CEO terlebih dahulu", src)

    def test_team_tools_are_in_every_staff_prompt(self):
        ctx, _ = server.build_dynamic_mcp_context_with_trace("halo", room="FINANCE", agent_id=29)
        for k in ('"action":"ask"', '"action":"propose"', '"action":"meeting"', "jangan berhenti di 'tidak bisa'"):
            self.assertIn(k, ctx)


class TeamIntentNudge(unittest.TestCase):
    def test_described_team_action_gets_one_nudge_then_tool_runs(self):
        replies = ["Laporan: pendapatan 0. Aksi: propose ke Growth untuk funnel.",
                   '[[TOOL_CALL:{"source":"team","action":"propose","to":"GROWTH","title":"Audit funnel konversi","brief":"Pendapatan Desember 0 padahal 46 tema aktif; butuh audit funnel dan satu perbaikan."}]]',
                   "Sudah diusulkan ke Growth."]
        prompts, proposed = [], []
        def fake(*a, **k):
            prompts.append(a[5])
            return replies[min(len(prompts) - 1, 2)], "FAKE"
        with _Patch(run_agent_llm_unified=fake, team_propose_work=lambda *a: (proposed.append(a) or (True, "ok"))):
            out, _ = server.run_agent_with_tool_loop("m", "", "", "s", [], "cek keuangan", executed_tools=[], room="FINANCE", agent_id=29, agent_name="Tika")
        self.assertEqual(len(proposed), 1)
        self.assertIn("belum menjalankan alatnya", prompts[1])
        self.assertEqual(out, "Sudah diusulkan ke Growth.")

    def test_plain_report_is_not_nudged(self):
        calls = []
        with _Patch(run_agent_llm_unified=lambda *a, **k: (calls.append(1) or ("Laporan rapi, tidak ada isu.", "FAKE"))):
            server.run_agent_with_tool_loop("m", "", "", "s", [], "cek", executed_tools=[], room="FINANCE", agent_id=29, agent_name="Tika")
        self.assertEqual(len(calls), 1)


class TownhallFlagGoesStale(unittest.TestCase):
    def test_flag_blocks_until_stale_timeout(self):
        self.assertFalse(server.townhall_meeting_active({"inTownHallMeeting": False}))
        self.assertTrue(server.townhall_meeting_active({"inTownHallMeeting": True, "townhallSetAt": time.time() - 60}))
        self.assertFalse(server.townhall_meeting_active({"inTownHallMeeting": True, "townhallSetAt": time.time() - (server.TOWNHALL_STALE_SEC + 60)}))

    def test_idle_townhall_auto_dismisses_back_to_desks(self):
        called = {}
        with _Patch(update_world_state=lambda patch, bump_chat=False: called.update(patch) or patch):
            # Masih aktif baru 2 menit -> tidak dibubarkan
            w_fresh = {"inTownHallMeeting": True, "townhallSetAt": time.time() - 120, "townhallLastActiveAt": time.time() - 120}
            server.maybe_dismiss_idle_townhall(w_fresh)
            self.assertEqual(called, {})
            # Sudah diam melewati batas idle -> otomatis dibubarkan!
            idle_age = server.TOWNHALL_IDLE_DISMISS_SEC + 120
            w_idle = {"inTownHallMeeting": True, "townhallSetAt": time.time() - idle_age, "townhallLastActiveAt": time.time() - idle_age}
            server.maybe_dismiss_idle_townhall(w_idle)
            self.assertIs(called.get("inTownHallMeeting"), False)


class LightTurnsSkipProductionRules(unittest.TestCase):
    """Sapaan/pertanyaan status tidak membawa aturan produksi dan skill penuh (hemat token); permintaan kerja tetap membawanya."""

    def setUp(self):
        import tempfile
        self.tmp = tempfile.mkdtemp()
        skill_md = os.path.join(self.tmp, "SKILL.md")
        with open(skill_md, "w", encoding="utf-8") as f:
            f.write("# Konten Social\nISI SKILL PENUH carousel reels konten instagram")
        self.fake_skill = {"slug": "luxvite-social-konten", "name": "Luxvite Social Konten", "enabled": True, "scope": "ALL",
                           "description": "konten instagram carousel reels progres mingguan", "triggers": ["carousel", "konten"], "absPath": skill_md}
        self.p = _Patch(list_all_hq_skills=lambda: [self.fake_skill],
                        build_obsidian_memory_context=lambda **k: ("", []),
                        build_live_system_facts_block=lambda *a, **k: "")
        self.p.__enter__()

    def tearDown(self):
        self.p.__exit__()

    def test_work_turn_detection(self):
        for light in ("halo, bagaimana progres konten minggu ini?", "sudah sampai mana?", "apa kabar tim social"):
            self.assertFalse(server.is_work_turn(light), light)
        for work in ("buatkan carousel 6 slide tema Candani", "tolong susun laporan keuangan", "setuju, gas", "ya kerjakan", "revisi caption slide 2"):
            self.assertTrue(server.is_work_turn(work), work)

    def test_light_question_gets_index_only(self):
        ctx, _ = server.build_dynamic_mcp_context_with_trace("halo, bagaimana progres konten minggu ini?", room="SOCIAL", agent_id=17)
        self.assertNotIn("ISI SKILL PENUH", ctx)
        self.assertNotIn("HASIL KERJA SOCIAL WAJIB", ctx)
        self.assertIn("luxvite-social-konten", ctx)  # katalog singkat tetap ada, skill dimuat saat perlu

    def test_work_request_gets_full_rules(self):
        ctx, _ = server.build_dynamic_mcp_context_with_trace("buatkan carousel konten 6 slide", room="SOCIAL", agent_id=17)
        self.assertIn("ISI SKILL PENUH", ctx)
        self.assertIn("HASIL KERJA SOCIAL WAJIB", ctx)

    def test_team_tasks_always_get_full_rules(self):
        ctx, _ = server.build_dynamic_mcp_context_with_trace("halo", room="SOCIAL", agent_id=17, force_skills=["luxvite-social-konten"])
        self.assertIn("ISI SKILL PENUH", ctx)
        self.assertIn("HASIL KERJA SOCIAL WAJIB", ctx)


class _DigestFixture(unittest.TestCase):
    """Model palsu + file sementara untuk uji ringkasan memori (tanpa tes sendiri)."""

    def setUp(self):
        import tempfile, json as _j
        self.tmp = tempfile.mkdtemp()
        self.chat = os.path.join(self.tmp, "chat.json")
        self.state = os.path.join(self.tmp, "digest.json")
        with open(self.chat, "w") as f:
            _j.dump({}, f)
        self.calls, self.paused = [], False
        self.reply = '[{"kind":"preferensi-ceo","text":"CEO ingin semua Reels tanpa harga dan memakai huruf Cormorant untuk judul."}]'
        def fake_llm(mid, ep, key, sys_p, hist, prompt, **k):
            self.calls.append(prompt)
            if isinstance(self.reply, Exception):
                raise self.reply
            return self.reply, "FAKE"
        self.p = _Patch(CHAT_HISTORY_FILE=self.chat, CHAT_DIGEST_STATE_FILE=self.state,
                        ensure_obsidian_vault_seeded=lambda force_sync=False: self.tmp,
                        _resolve_agent_model_creds=lambda aid: ("m", "", ""),
                        run_agent_llm_unified=fake_llm, _office_paused=lambda: self.paused)
        self.p.__enter__()

    def tearDown(self):
        self.p.__exit__()

    def msgs(self, n, start=0):
        return [{"id": f"c{i}", "isCEO": i % 2 == 0, "sender": "CEO" if i % 2 == 0 else "Senna", "text": f"pesan nomor {i} tentang konten"}
                for i in range(start, start + n)]

    def memory(self):
        p = os.path.join(self.tmp, server.AGENT_NOTE)
        if not os.path.exists(p):
            return ""
        with open(p, encoding="utf-8") as f:
            return f.read()


class NewChatDay(_DigestFixture):
    """Hari baru = obrolan bersih. Sisa obrolan kemarin diringkas ke memori dan diarsipkan dulu, jadi tim tetap ingat."""

    def setUp(self):
        super().setUp()
        self.day_file = os.path.join(self.tmp, "chat_day.json")
        self.p2 = _Patch(CHAT_DAY_FILE=self.day_file, bump_world_chat_version=lambda *a, **k: None)
        self.p2.__enter__()
        server.start_new_chat_day("2026-12-09", background=False)

    def tearDown(self):
        self.p2.__exit__()
        super().tearDown()

    def test_new_day_clears_chat_after_saving_memory_and_archive(self):
        server.save_chat_histories({"DEPT_SOCIAL": self.msgs(3), "TOWNHALL": self.msgs(2)})
        self.assertTrue(server.maybe_start_new_chat_day("2026-12-10", background=False))
        self.assertEqual(server.load_chat_histories(), {})
        self.assertEqual(len(self.calls), 2)  # pesan yang masih di jendela pun ikut diringkas
        self.assertIn("Reels tanpa harga", self.memory())
        with open(os.path.join(self.tmp, "arsip", "obrolan", "2026-12-09.md"), encoding="utf-8") as f:
            self.assertIn("pesan nomor 0 tentang konten", f.read())
        self.assertFalse(server.maybe_start_new_chat_day("2026-12-10", background=False))
        self.assertEqual(len(self.calls), 2)

    def test_already_digested_messages_are_not_summarized_again(self):
        server.save_chat_histories({"DEPT_SOCIAL": self.msgs(14)})
        server.summarize_room_chat("DEPT_SOCIAL")
        self.assertEqual(len(self.calls), 1)
        server.maybe_start_new_chat_day("2026-12-10", background=False)
        self.assertEqual(len(self.calls), 2)
        self.assertNotIn("pesan nomor 0 ", self.calls[1])  # hanya sisa yang belum diringkas
        self.assertIn("pesan nomor 13 ", self.calls[1])

    def test_stale_tab_cannot_bring_yesterday_back(self):
        old_epoch = server.load_chat_day()["epoch"]
        server.save_chat_histories({"TOWNHALL": self.msgs(2)})
        server.maybe_start_new_chat_day("2026-12-10", background=False)
        fresh_id = f"cli_{int(time.time() * 1000) + 5}_abc"
        server.merge_client_chat_histories({"TOWNHALL": self.msgs(2) + [{"id": fresh_id, "isCEO": True, "text": "pagi tim"}]}, epoch=old_epoch)
        self.assertEqual([m["text"] for m in server.load_chat_histories()["TOWNHALL"]], ["pagi tim"])

    def test_current_tab_merges_normally(self):
        epoch = server.load_chat_day()["epoch"]
        server.merge_client_chat_histories({"TOWNHALL": self.msgs(2)}, epoch=epoch)
        self.assertEqual(len(server.load_chat_histories()["TOWNHALL"]), 2)

    def test_server_and_browser_follow_the_chat_day(self):
        with open(server.__file__, encoding="utf-8") as f:
            src = f.read()
        save = src[src.index('self.path.startswith("/api/chat-state/save")'):][:700]
        self.assertIn("maybe_start_new_chat_day(", save)
        self.assertIn('epoch=body.get("chatEpoch")', save)
        self.assertIn('resp["chatEpoch"]', src)
        with open(os.path.join(os.path.dirname(server.__file__), "index.html"), encoding="utf-8") as f:
            html = f.read()
        self.assertIn("luxvite_chat_epoch", html)
        self.assertIn("chatEpoch: CHAT_EPOCH", html)
        apply = html[html.index("function applyChatAndBoardPayload"):][:900]
        self.assertIn("data.chatEpoch", apply)


class ChatDigestToMemory(_DigestFixture):
    """Ringkasan otomatis ala Hermes: pesan yang tergeser keluar jendela riwayat diringkas jadi fakta tahan lama di INGATAN.md."""

    def test_batch_waits_until_enough_messages_leave_the_window(self):
        self.assertEqual(server.chat_digest_batch(self.msgs(10), "", window=6), [])  # baru 4 di luar jendela
        batch = server.chat_digest_batch(self.msgs(12), "", window=6)
        self.assertEqual([m["id"] for m in batch], [f"c{i}" for i in range(6)])

    def test_batch_continues_after_pointer_and_skips_team_activity(self):
        hist = self.msgs(20)
        hist[8] = {"id": "c8", "isCEO": False, "auto": True, "kind": "handover", "text": "setor hasil"}
        hist[9] = {"id": "c9", "isCEO": False, "transient": True, "text": "Menyiapkan jawaban..."}
        batch = server.chat_digest_batch(hist, "c5", window=6)
        self.assertEqual([m["id"] for m in batch], ["c6", "c7", "c10", "c11", "c12", "c13"])

    def test_large_backlog_only_reads_recent_part(self):
        batch = server.chat_digest_batch(self.msgs(300), "", window=6)
        self.assertEqual(len(batch), server.CHAT_DIGEST_MAX)
        self.assertEqual(batch[-1]["id"], "c293")

    def test_summary_saved_to_memory_once(self):
        server.save_chat_histories({"DEPT_SOCIAL": self.msgs(14)})
        server.summarize_room_chat("DEPT_SOCIAL")
        self.assertEqual(len(self.calls), 1)
        self.assertIn("Reels tanpa harga", self.memory())
        server.summarize_room_chat("DEPT_SOCIAL")  # tidak ada pesan baru di luar jendela
        self.assertEqual(len(self.calls), 1)

    def test_failed_call_keeps_pointer_for_next_time(self):
        server.save_chat_histories({"DEPT_SOCIAL": self.msgs(14)})
        self.reply = RuntimeError("kuota habis")
        server.summarize_room_chat("DEPT_SOCIAL")
        self.assertEqual(self.memory(), "")
        self.reply = '[{"kind":"keputusan","text":"Feed minggu ini fokus pada tema adat Bugis dengan tiga carousel."}]'
        server.summarize_room_chat("DEPT_SOCIAL")
        self.assertIn("tema adat Bugis", self.memory())

    def test_nothing_worth_keeping_moves_pointer_without_saving(self):
        server.save_chat_histories({"TOWNHALL": self.msgs(14)})
        self.reply = "Tidak ada yang perlu disimpan. []"
        server.summarize_room_chat("TOWNHALL")
        server.summarize_room_chat("TOWNHALL")
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.memory(), "")

    def test_paused_office_makes_no_ai_call(self):
        server.save_chat_histories({"DEPT_SOCIAL": self.msgs(14)})
        self.paused = True
        server.summarize_room_chat("DEPT_SOCIAL")
        self.assertEqual(self.calls, [])

    def test_save_handler_schedules_digest(self):
        with open(server.__file__, encoding="utf-8") as f:
            src = f.read()
        handler = src[src.index('self.path.startswith("/api/chat-state/save")'):][:600]
        self.assertIn("schedule_chat_digest(", handler)

    def test_staff_only_chatter_is_not_digested(self):
        staff = [{"id": f"s{i}", "isCEO": False, "sender": "Senna", "text": f"catatan staf {i}"} for i in range(14)]
        server.save_chat_histories({"DEPT_SOCIAL": staff})
        server.summarize_room_chat("DEPT_SOCIAL")
        self.assertEqual(self.calls, [])


class CeoRuleDetection(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = tempfile.mkdtemp()
        self.p = _Patch(ensure_obsidian_vault_seeded=lambda force_sync=False: self.tmp)
        self.p.__enter__()

    def tearDown(self):
        self.p.__exit__()

    def test_time_span_is_not_a_rule(self):
        self.assertEqual(server.capture_ceo_standing_rule("Susun rencana konten Instagram @luxvite.id untuk 3 hari ke depan."), "")
        self.assertEqual(server.capture_ceo_standing_rule("Tolong siapkan jadwal posting untuk minggu ke depan ya."), "")

    def test_real_rules_still_saved(self):
        self.assertTrue(server.capture_ceo_standing_rule("Mulai sekarang semua Reels dibuat tanpa mencantumkan harga."))
        self.assertTrue(server.capture_ceo_standing_rule("Ke depannya jangan pakai huruf Arial lagi di konten."))


class ReviewFollowUps(unittest.TestCase):
    def html(self):
        return open(os.path.join(os.path.dirname(server.__file__), "index.html"), encoding="utf-8").read()

    def test_room_views_use_the_open_room_key(self):
        html = self.html()
        self.assertIn("function activeChatHistoryKey(", html)
        self.assertNotIn('const activeKey = isTownHallChatMode ? "TOWNHALL" : currentModalAgentId;', html)
        approve = html[html.index("async function approveAndDispatchFromChat"):][:400]
        self.assertIn("activeChatHistoryKey()", approve)
        townhall = html[html.index("function openTownHallDiscussionModal"):][:400]
        self.assertIn("currentCustomMeetingPreset = null", townhall)

    def test_replies_render_only_into_their_own_room(self):
        html = self.html()
        self.assertIn("function renderChatIfActive(", html)
        self.assertGreaterEqual(html.count("renderChatIfActive(historyKey)"), 5)

    def test_coordination_bubbles_are_hidden_activity_not_stored(self):
        html = self.html()
        block = html[html.index("Also append live coordination dialogue"):][:900]
        self.assertEqual(block.count("transient: true, auto: true"), 2)

    def test_meeting_decisions_stay_visible(self):
        self.assertIn('"review_pass", "review_ceo", "meeting_decision"', self.html())

    def test_unauthenticated_and_readonly_chat_completely_locked(self):
        html = self.html()
        self.assertIn("body.live-readonly-mode #modal-progress", html)
        for fn in (
            "function openCustomMeetingChatModal(",
            "function openTownHallDiscussionModal(",
            "function openDepartmentChatModal(",
            "function openProgressModal(",
            "async function submitAgentPrompt(",
            "async function finishMeetingAndExecuteTasks(",
            "function resetCurrentChatThread(",
        ):
            snippet = html[html.index(fn):][:260]
            self.assertIn("IS_LIVE_READONLY || !IS_AUTHENTICATED", snippet, fn)

    def test_wrong_field_error_keeps_the_token(self):
        fn = self.html()[self.html().index("async function saveMetaConnection"):][:1600]
        self.assertIn("if (j.ok)", fn)
        ok_block = fn[fn.index("if (j.ok)"):][:320]
        self.assertIn('document.getElementById(threads ? "social-threads-token" : "social-user-token").value = ""', ok_block)


class TaskboardStaysReadable(unittest.TestCase):
    """Papan Tugas tidak menggambar semua tugas: filter status/departemen/cari, yang perlu CEO di atas, 20 per halaman."""

    def html(self):
        with open(os.path.join(os.path.dirname(server.__file__), "index.html"), encoding="utf-8") as f:
            return f.read()

    def test_list_is_filtered_sorted_and_paged(self):
        html = self.html()
        self.assertIn("const TASKBOARD_PAGE = 20;", html)
        self.assertIn("function filterTaskboard(", html)
        body = html[html.index("// TASKBOARD — Interactive Persistent Taskboard"):][:6000]
        self.assertNotIn("${tasks.map(t =>", body)  # tidak lagi menggambar seluruh daftar
        self.assertIn("filterTaskboard(", body)
        self.assertIn("Tampilkan", body)

    def test_typing_in_filters_survives_live_refresh(self):
        html = self.html()
        self.assertIn('id="taskboard-shell"', html)
        self.assertIn("function renderTaskboardList(", html)


class SloppyTagClosingStillCounts(unittest.TestCase):
    """Model sering menutup tag hasil dengan `]`, `}]` atau tanpa penutup walau JSON-nya valid. Dulu hasil itu dianggap tidak ada (REVISI)."""

    def test_valid_json_is_read_whatever_the_closing(self):
        cases = ['[[REEL_REQUEST:{"theme":"badrika","slides":[1,2]}]',
                 '[[REEL_REQUEST: {"theme":"badrika","slides":[1,2]}\n}]\n\nlanjut',
                 '[[REEL_REQUEST:{"theme":"badrika","slides":[1,2]}]]',
                 '[[REEL_REQUEST:{"theme":"badrika","slides":[1,2]}']
        for text in cases:
            raws = server.extract_tag_payloads(text, "REEL_REQUEST")
            self.assertEqual(len(raws), 1, text)
            self.assertEqual(server.json.loads(raws[0], strict=False)["slides"], [1, 2])

    def test_several_tags_and_strip_leaves_the_rest(self):
        text = 'Pembuka\n[[OUTPUT_FILE:{"title":"A","content":"x]]y"}]]\nTengah\n[[OUTPUT_FILE:{\n "title": "B"\n}\n}]\nPenutup'
        self.assertEqual([server.json.loads(r)["title"] for r in server.extract_tag_payloads(text, "OUTPUT_FILE")], ["A", "B"])
        left = server.strip_tag_blocks(text, ("OUTPUT_FILE",))
        self.assertEqual([l for l in left.splitlines() if l.strip()], ["Pembuka", "Tengah", "Penutup"])

    def test_output_file_body_may_be_written_as_is(self):
        """Dokumen di dalam string JSON sering ditolak (kutip, \, rumus). Isi boleh ditulis polos sampai [[END_FILE]]."""
        body = '# Judul "kutip"\n] bukan penutup, rumus =IF($G$2="1",1,0) \\li>\nbaris akhir [[00-INDEX]]'
        text = 'Awal\n[[OUTPUT_FILE:{"title":"A","format":"md","purpose":"p"}]]\n' + body + '\n[[END_FILE]]\nAkhir'
        raws = server.extract_tag_payloads(text, "OUTPUT_FILE")
        self.assertEqual(server.json.loads(raws[0])["content"], body)
        self.assertEqual(server.strip_tag_blocks(text, ("OUTPUT_FILE",)).split(), ["Awal", "Akhir"])

    def test_output_file_without_end_marker_is_not_saved_as_complete(self):
        text = '[[OUTPUT_FILE:{"title":"A","format":"md","purpose":"p"}]]\nisi terpotong'
        self.assertNotIn("content", server.json.loads(server.extract_tag_payloads(text, "OUTPUT_FILE")[0]))
        res = server.save_output_file({"title": "A", "format": "md", "purpose": "p"}, room="FINANCE")
        self.assertIn("END_FILE", res["error"])

    def test_broken_json_still_returned_so_staff_hear_why(self):
        raws = server.extract_tag_payloads('[[POST_PACKAGE:{"title": "A", }]]', "POST_PACKAGE")
        self.assertEqual(len(raws), 1)
        with self.assertRaises(ValueError):
            server.json.loads(raws[0], strict=False)

    def test_tool_loop_saves_package_with_sloppy_closing(self):
        saved = []
        reply = 'Siap.\n[[POST_PACKAGE:{\n "title": "Hablur",\n "slides": [{"layout": "photo"}]\n}\n}]\n'
        with _Patch(run_agent_llm_unified=lambda *a, **k: (reply, "FAKE"),
                    save_post_package=lambda obj, **k: saved.append(obj) or {"ok": True, "dir": "content-queue/x", "slides": [1]}):
            out, _ = server.run_agent_with_tool_loop("m", "", "", "s", [], "buat", executed_tools=[], room="SOCIAL", agent_id=2, agent_name="Cleo")
        self.assertEqual(saved[0]["title"], "Hablur")
        self.assertIn("✅ Paket posting tersimpan", out)
        self.assertNotIn("POST_PACKAGE", out)


class ModelRoundRobinRetry(unittest.TestCase):
    """Utama gagal -> cadangan; cadangan juga gagal -> utama dicoba lagi, bergantian, dengan batas putaran agar tugas tidak menggantung."""

    def run_with(self, outcomes, fallback="FB"):
        calls = []

        def fake(model_id, *a, **k):
            calls.append(model_id)
            ok = outcomes.pop(0)
            if not ok:
                raise RuntimeError(f"Timeout: Model '{model_id}' tidak merespons")
            return f"jawaban {model_id}", f"API ({model_id})"

        with _Patch(_run_single_llm_provider=fake, record_model_health_event=lambda *a, **k: None,
                    _resolve_fallback_model_for_agent=lambda *a, **k: fallback,
                    _resolve_model_creds_by_id=lambda m: ("", ""), LLM_RETRY_PAUSE_SEC=0):
            try:
                return calls, server.run_agent_llm_unified("UTAMA", "", "", "s", [], "p", agent_id=3)
            except RuntimeError as e:
                return calls, e

    def test_primary_tried_again_after_fallback_fails(self):
        calls, res = self.run_with([False, False, True])
        self.assertEqual(calls, ["UTAMA", "FB", "UTAMA"])
        self.assertEqual(res[0], "jawaban UTAMA")

    def test_fallback_answer_is_used(self):
        calls, res = self.run_with([False, True])
        self.assertEqual(calls, ["UTAMA", "FB"])
        self.assertIn("Fallback dari UTAMA", res[1])

    def test_gives_up_after_bounded_rounds(self):
        calls, res = self.run_with([False] * 10)
        self.assertEqual(calls, ["UTAMA", "FB"] * server.LLM_RETRY_ROUNDS)
        self.assertIsInstance(res, RuntimeError)
        self.assertIn("FB", str(res))

    def test_without_fallback_primary_is_still_retried(self):
        calls, res = self.run_with([False, True], fallback="")
        self.assertEqual(calls, ["UTAMA", "UTAMA"])


class ManagerApprovesInsteadOfCeo(unittest.TestCase):
    """Usulan aksi diputuskan kepala departemen (atau Raka bila yang mengusulkan kepala departemennya sendiri), bukan menunggu CEO."""

    def setUp(self):
        cfg = server.load_autopilot_config()
        cfg["pendingApprovals"], cfg["approvalHistory"] = [], []
        with server.AUTOPILOT_LOCK:
            server._save_autopilot_config_unlocked(cfg)

    def queue(self, kind="MCP_TOOL", room="SOCIAL", agent_id=None):
        aid = agent_id if agent_id is not None else server.DEPT_SQUADS["SOCIAL"]["staff"][0]["id"]
        with _Patch(notify_telegram_approval_proposal=lambda *a, **k: None, schedule_manager_approvals=lambda: None):
            return server._queue_agent_action_for_ceo_approval(kind, "Atur kupon", "detail", {"tool": "t"}, room=room, agent_id=aid, agent_name="x")

    def test_reviewer_is_manager_unless_manager_asked(self):
        social = server.DEPT_SQUADS["SOCIAL"]
        pick = server.pick_approval_reviewer
        self.assertEqual(pick({"dept": "SOCIAL", "agentId": social["staff"][0]["id"]})["id"], social["manager"]["id"])
        self.assertEqual(pick({"dept": "SOCIAL", "agentId": social["manager"]["id"]})["id"], server.hq_team.GM_ID)
        self.assertEqual(pick({"dept": "ENGINEERING", "agentId": server.DEPT_SQUADS["ENGINEERING"]["manager"]["id"]})["id"], server.hq_team.GM_ID)
        self.assertEqual(pick({"dept": "ADMIN", "agentId": server.hq_team.GM_ID})["id"], server.DEPT_SQUADS["ADMIN"]["manager"]["id"])

    def run_sweep(self, reply):
        acted = []

        def llm(*a, **k):
            if isinstance(reply, Exception):
                raise reply
            return reply, "FAKE"

        with _Patch(run_agent_llm_unified=llm, _resolve_agent_model_creds=lambda aid: ("m", "", ""),
                    handle_autopilot_approval_action=lambda i, act: acted.append((i, act)) or {"ok": True},
                    post_room_chat=lambda *a, **k: None, _office_paused=lambda: False):
            server.run_manager_approvals()
        return acted

    def test_approve_runs_the_action(self):
        apv = self.queue()
        acted = self.run_sweep('{"decision":"APPROVE","reason":"sesuai batas kupon"}')
        self.assertEqual(acted, [(apv, "approve")])
        hist = server.load_autopilot_config()["approvalHistory"][0]
        self.assertEqual((hist["decision"], hist["reviewer"]), ("APPROVE", server.DEPT_SQUADS["SOCIAL"]["manager"]["name"]))

    def test_reject_dismisses(self):
        apv = self.queue()
        self.assertEqual(self.run_sweep('{"decision":"REJECT","reason":"angka belum dicek"}'), [(apv, "dismiss")])

    def test_model_down_leaves_it_pending(self):
        self.queue()
        self.assertEqual(self.run_sweep(RuntimeError("Timeout")), [])
        self.assertEqual(len(server.load_autopilot_config()["pendingApprovals"]), 1)

    def test_first_post_approval_publishes_not_a_project(self):
        ran = []
        cfg = server.load_autopilot_config()
        cfg["pendingApprovals"] = [{"id": "appr_x", "kind": "SOCIAL_PUBLISH", "dept": "SOCIAL", "payload": {"queueId": "q", "platform": "instagram"}}]
        with server.AUTOPILOT_LOCK:
            server._save_autopilot_config_unlocked(cfg)
        with _Patch(_execute_approved_agent_action=lambda item: ran.append(item["kind"]),
                    _execute_single_department_project=lambda *a, **k: ran.append("PROJECT")):
            server.handle_autopilot_approval_action("appr_x", "approve")
            time.sleep(0.2)
        self.assertEqual(ran, ["SOCIAL_PUBLISH"])

    def test_checker_and_triage_decide_themselves(self):
        src = open(server.__file__, encoding="utf-8").read()
        for phrase in ("Keputusan isi, prioritas, dan persetujuan adalah wewenangmu", "ESCALATE hanya bila terhambat akses"):
            self.assertTrue(phrase in src, phrase)


class TimeoutsFitMeasuredLatency(unittest.TestCase):
    """10 Des 2026: mac-hermes (9router) berhasil dalam 108-155 dtk untuk prompt staf; Claude Haiku lokal 32 dtk untuk tugas kecil."""

    def test_router_waits_long_enough(self):
        self.assertGreaterEqual(server.LIVE_LLM_TIMEOUT_SEC, 200)

    def test_local_claude_fallback_waits_long_enough(self):
        self.assertGreaterEqual(server.LOCAL_CLAUDE_CLI_TIMEOUT_SEC, 100)


class ScheduledPublishing(unittest.TestCase):
    """Konten SIAP_POSTING terbit sendiri saat jam tayangnya tiba; posting pertama per platform diputuskan Senna dulu."""

    NOW = time.mktime(time.strptime("2026-12-11 19:05", "%Y-%m-%d %H:%M"))

    def item(self, iid, when, title="Verona", status="SIAP_POSTING"):
        return {"id": iid, "status": status, "qa": "PASS", "platform": "instagram", "title": title, "postTime": when,
                "caption": "Caption Verona", "format": "carousel", "slides": [1, 2, 3], "agentName": "Cleo"}

    def run_pub(self, items, approved=True):
        published, queued, saved = [], [], []
        cfg = {"firstPostApproved": {"instagram": True} if approved else {}}
        with _Patch(load_content_queue=lambda: items, save_content_queue=lambda q: saved.append(True),
                    execute_social_publish=lambda qid, plat: published.append((qid, plat)) or {"ok": True, "permalink": "https://ig/p/1"},
                    _queue_agent_action_for_ceo_approval=lambda *a, **k: queued.append((a, k)) or "appr_1",
                    post_room_chat=lambda *a, **k: None):
            server.run_scheduled_publishing(now=self.NOW, cfg=cfg)
        return published, queued

    def test_due_item_is_published(self):
        pub, q = self.run_pub([self.item("a", "Jumat 2026-12-11 19:00 WITA")])
        self.assertEqual(pub, [("a", "instagram")])
        self.assertEqual(q, [])

    def test_future_stale_and_held_items_wait(self):
        items = [self.item("future", "Sabtu 2026-12-12 19:00 WITA"), self.item("stale", "Sabtu 2026-11-28 19:00 WITA"),
                 self.item("held", "Jumat 2026-12-11 18:00 WITA", title="TAHAN - B2B"), self.item("draft", "Jumat 2026-12-11 19:00 WITA", status="SIAP_DIPAKAI")]
        self.assertEqual(self.run_pub(items), ([], []))

    def test_first_post_goes_to_manager_once(self):
        items = [self.item("a", "Jumat 2026-12-11 19:00 WITA")]
        pub, q = self.run_pub(items, approved=False)
        self.assertEqual(pub, [])
        self.assertEqual(q[0][0][0], "SOCIAL_PUBLISH")
        self.assertEqual(q[0][0][3], {"queueId": "a", "platform": "instagram"})
        self.assertEqual(self.run_pub(items, approved=False), ([], []))  # tidak diusulkan dua kali

    def test_manager_sees_the_content_and_team_work(self):
        seen = {}
        q = [self.item("a", "Jumat 2026-12-11 19:00 WITA")]
        tb = [{"dept": "SOCIAL", "status": "IN_PROGRESS", "title": "Konten Selasa guest memories", "agentName": "Arka"}]

        def llm(mid, ep, key, sys_p, hist, prompt, **k):
            seen["prompt"] = prompt
            return '{"decision":"APPROVE","reason":"ok"}', "FAKE"

        with _Patch(load_content_queue=lambda: q, load_taskboard=lambda: tb, run_agent_llm_unified=llm,
                    _resolve_agent_model_creds=lambda aid: ("m", "", "")):
            server._manager_decide({"kind": "SOCIAL_PUBLISH", "dept": "SOCIAL", "title": "Posting pertama", "payload": {"queueId": "a", "platform": "instagram"}},
                                   server.DEPT_SQUADS["SOCIAL"]["manager"])
        for part in ("Caption Verona", "3 slide", "QA: PASS", "Konten Selasa guest memories"):
            self.assertTrue(part in seen["prompt"], part)


class StuckTasksComeBack(unittest.TestCase):
    """Tugas REVISI/GAGAL tidak menunggu CEO: diulang otomatis (maks. 2x, jeda 2 jam), lalu ditutup ke arsip dengan kabar dari manajer."""

    NOW = time.mktime(time.strptime("2026-12-10 16:00", "%Y-%m-%d %H:%M"))

    def task(self, tid, status="REVISI", updated="2026-12-10 09:00:00 WITA", retries=0, dept="SOCIAL"):
        return {"id": tid, "status": status, "dept": dept, "title": f"Tugas {tid}", "updatedAt": updated, "autoRetries": retries,
                "baseInstruction": "Buat carousel", "instruction": "Buat carousel\n\n[REVISI 1] lama", "revisionRound": 1, "failCount": 2,
                "detail": "Tidak ada hasil tersimpan."}

    def run_rev(self, tb):
        saved, archived, chats = [], [], []
        with _Patch(load_taskboard=lambda: tb, save_taskboard=lambda t: saved.append([dict(x) for x in t]),
                    archive_tasks=lambda items: archived.extend(items), post_room_chat=lambda *a, **k: chats.append(a)):
            n = server.revive_stuck_tasks(now=self.NOW)
        return n, (saved[-1] if saved else tb), archived, chats

    def test_old_failure_is_retried_with_fresh_counters(self):
        n, tb, _, chats = self.run_rev([self.task("a")])
        t = tb[0]
        self.assertEqual((t["status"], t["autoRetries"], t["revisionRound"], t["failCount"]), ("TODO", 1, 0, 0))
        self.assertIn("[PERCOBAAN ULANG OTOMATIS 1/2]", t["instruction"])
        self.assertIn("Tidak ada hasil tersimpan.", t["instruction"])
        self.assertNotIn("[REVISI 1] lama", t["instruction"])
        self.assertTrue(chats)

    def test_recent_failure_and_access_block_wait(self):
        tb = [self.task("baru", updated="2026-12-10 15:30:00 WITA"), self.task("akses", status="BUTUH_CEO")]
        n, out, archived, _ = self.run_rev(tb)
        self.assertEqual(n, 0)
        self.assertEqual([t["status"] for t in out], ["REVISI", "BUTUH_CEO"])

    def test_after_two_retries_task_is_closed_to_archive(self):
        n, out, archived, chats = self.run_rev([self.task("habis", retries=2)])
        self.assertEqual(out, [])
        self.assertEqual(archived[0]["id"], "habis")
        self.assertEqual(archived[0]["status"], "GAGAL")
        self.assertIn("ditutup", chats[0][2])

    def test_at_most_a_few_per_round(self):
        n, out, _, _ = self.run_rev([self.task(str(i)) for i in range(8)])
        self.assertEqual(n, server.STUCK_REVIVE_PER_ROUND)

    FORMAT_FAIL = "Tidak menyimpan hasil meski sudah diminta membetulkan format: Tidak ada hasil tersimpan."

    def test_format_failure_gets_one_retry_only(self):
        t = self.task("fmt")
        t["detail"] = self.FORMAT_FAIL
        _, out, _, _ = self.run_rev([t])
        self.assertEqual((out[0]["status"], out[0]["autoRetries"]), ("TODO", 1))
        self.assertIn("[PERCOBAAN ULANG OTOMATIS 1/1]", out[0]["instruction"])

    def test_format_failure_after_one_retry_is_closed(self):
        t = self.task("fmt2", retries=1)
        t["detail"] = self.FORMAT_FAIL
        _, out, archived, _ = self.run_rev([t])
        self.assertEqual(out, [])
        self.assertEqual((archived[0]["id"], archived[0]["status"]), ("fmt2", "GAGAL"))

    def test_infrastructure_failure_still_gets_two_retries(self):
        t = self.task("infra", retries=1)
        t["detail"] = "Gagal 2x, menunggu CEO. Error terakhir: Network is unreachable"
        _, out, archived, _ = self.run_rev([t])
        self.assertEqual((out[0]["status"], out[0]["autoRetries"]), ("TODO", 2))
        self.assertIn("2/2", out[0]["instruction"])
        self.assertEqual(archived, [])


class CheckerMustGiveVerdict(unittest.TestCase):
    def test_missing_verdict_is_asked_again(self):
        asked = []
        out = server.ensure_gate_verdict("**Inspecting the file** saya cek dulu", lambda: asked.append(1) or "[[GATE:PASS]] lengkap")
        self.assertEqual(asked, [1])
        self.assertEqual(server._parse_quality_gate(out), "PASS")

    def test_present_verdict_is_kept(self):
        self.assertEqual(server.ensure_gate_verdict("[[GATE:REVISI]] x", lambda: self.fail("tidak perlu bertanya")), "[[GATE:REVISI]] x")

    def test_second_answer_without_verdict_keeps_first(self):
        self.assertEqual(server.ensure_gate_verdict("A", lambda: "B"), "A")


class LastStepSavesWork(unittest.TestCase):
    def test_agent_still_asking_tools_gets_one_save_turn(self):
        saved, prompts = [], []

        def llm(mid, ep, key, sys_p, hist, prompt, **k):
            prompts.append(prompt)
            if "LANGKAH ALAT SUDAH HABIS" in prompt:
                return '[[POST_PACKAGE:{"title":"Hablur","slides":[1]}]]', "FAKE"
            return '[[LOAD_SKILL:"tidak-ada"]]', "FAKE"

        with _Patch(run_agent_llm_unified=llm, read_hq_skill=lambda slug: {"ok": False, "error": "tidak ada"},
                    save_post_package=lambda obj, **k: saved.append(obj) or {"ok": True, "dir": "content-queue/x", "slides": [1]}):
            out, _ = server.run_agent_with_tool_loop("m", "", "", "s", [], "buat", executed_tools=[], room="SOCIAL", agent_id=2, agent_name="Cleo", max_steps=2)
        self.assertEqual(saved[0]["title"], "Hablur")
        self.assertNotIn("HASIL TIDAK TUNTAS", out)


class StaleContentArchived(unittest.TestCase):
    def test_slots_long_past_are_archived_and_reported(self):
        now = time.mktime(time.strptime("2026-12-10 16:00", "%Y-%m-%d %H:%M"))
        q = [{"id": "lama", "status": "SIAP_POSTING", "postTime": "Sabtu 2026-11-28 19:00 WITA", "title": "Lama"},
             {"id": "besok", "status": "SIAP_POSTING", "postTime": "Jumat 2026-12-11 19:00 WITA", "title": "Besok"},
             {"id": "doc", "status": "SIAP_DIPAKAI", "postTime": "", "title": "Dok"}]
        chats = []
        with _Patch(load_content_queue=lambda: q, save_content_queue=lambda x: None, post_room_chat=lambda *a, **k: chats.append(a)):
            n = server.archive_stale_content(now=now)
        self.assertEqual(n, 1)
        self.assertEqual([x["status"] for x in q], ["ARSIP", "SIAP_POSTING", "SIAP_DIPAKAI"])
        self.assertIn("jadwal", q[0]["archivedReason"])
        self.assertIn("Lama", chats[0][2])


class Pm2AtelierAndSelfHeal(unittest.TestCase):
    def test_clean_subproc_env_strips_pm2_ipc_vars(self):
        env = server._clean_subproc_env({"NODE_CHANNEL_FD": "3", "NODE_CHANNEL_SERIALIZATION_MODE": "json", "PATH": "/usr/bin"})
        self.assertNotIn("NODE_CHANNEL_FD", env)
        self.assertNotIn("NODE_CHANNEL_SERIALIZATION_MODE", env)
        self.assertEqual(env["PATH"], "/usr/bin")

    def test_atelier_writer_honors_api_model_without_forcing_agy_cli(self):
        with tempfile.TemporaryDirectory() as work:
            bp = (
                "<!doctype html><html><head><link rel='stylesheet' href='/fonts/fonts.css'>"
                "<style>:root{--bg:#fff;--fg:#111} body{background:var(--bg);color:var(--fg)}</style></head>"
                "<body><section id='cover'><h1 data-lux-field='title'>{{coupleName}}</h1>"
                "<button id='btn-open'>Buka Undangan</button></section>"
                "<script>document.getElementById('btn-open').onclick=function(){};</script></body></html>"
            )
            for fn in ("blueprint.html", "KONTRAK.md", "BRIEF.md", "RISET.md"):
                with open(os.path.join(work, fn), "w", encoding="utf-8") as f:
                    f.write(bp if fn == "blueprint.html" else fn)
            new_css = ":root { --bg: #0f172a; --fg: #f8fafc; --accent: #c4983a; }\n" + ("section { padding: 24px; color: var(--fg); background: var(--bg); }\n" * 10)
            fake_reply = (
                '[[ATELIER_TOOL:{"action":"write_asset","name":"arch.svg","content":"<svg xmlns=\\"http://www.w3.org/2000/svg\\" viewBox=\\"0 0 10 10\\"><circle cx=\\"5\\" cy=\\"5\\" r=\\"4\\"/></svg>"}]]\n'
                + '[[ATELIER_TOOL:' + server.json.dumps({"action": "set_style", "css": new_css}) + ']]\n'
                + '[[ATELIER_TOOL:{"action":"done","summary":" CSS dan SVG baru diterapkan."}]]'
            )
            with _Patch(
                _resolve_agent_model_creds=lambda aid: ("luxvite-team", "http://127.0.0.1:20128/v1", "sk-test"),
                _blueprint_contract=lambda et: ("bp.html", bp, ["coupleName"], ["title"], ["btn-open"]),
                _agy_run=lambda *a, **k: self.fail("Tidak boleh memaksa Antigravity CLI saat Vino memakai API endpoint"),
                run_agent_llm_unified=lambda *a, **k: (fake_reply, "API (luxvite-team)"),
            ):
                summary, eng = server._atelier_writer_turn("Tulis tema baru", work, "PERSONAL", {})
            self.assertIn("API", eng)
            self.assertTrue(os.path.isfile(os.path.join(work, "assets", "arch.svg")))
            master = open(os.path.join(work, "master.html"), encoding="utf-8").read()
            self.assertIn("--accent: #c4983a", master)
            self.assertIn("{{coupleName}}", master)
            self.assertIn("document.getElementById('btn-open')", master)

    def test_self_diagnose_heals_email_crlf_and_infra_failed_tasks(self):
        em_state = {
            "inbox": {
                "a575761db817": {
                    "messageId": "<m1@mail.gmail.com>\r\n",
                    "references": "<r1@mail.gmail.com>\r\n <r2@luxvite.id>",
                    "subject": "Re: Test\r\n Email",
                }
            }
        }
        tb = [
            {
                "id": "t_email",
                "dept": "ADMIN",
                "title": "Balas email",
                "status": "GAGAL",
                "failCount": 2,
                "triaged": 1,
                "instruction": "Balas email klien\n\n[ARAHAN RAKA] satu baris\n\nError terakhir: Header values may not contain linefeed or carriage return characters",
                "detail": "Gagal 2x",
            },
            {
                "id": "t_theme",
                "dept": "THEMES",
                "title": "Draf Tema 1",
                "status": "GAGAL",
                "failCount": 2,
                "triaged": 1,
                "instruction": "Rakit master",
                "detail": 'Gagal 2x. Error terakhir: Pemotretan pratinjau gagal: center|static","scrollHeightMobile":7924,"pageErrors":[]}',
            },
            {
                "id": "t_real_fail",
                "dept": "SOCIAL",
                "title": "Konten ditolak QA",
                "status": "GAGAL",
                "failCount": 2,
                "instruction": "Buat carousel",
                "detail": "Ditolak QA 2x karena headline klise",
            },
        ]
        with _Patch(
            load_email_cs_config=lambda: em_state,
            save_email_cs_config=lambda c: em_state.update(c),
            load_taskboard=lambda: tb,
            save_taskboard=lambda new_tb: None,
        ):
            rep = server.run_hq_self_diagnose(auto_heal=True)
        self.assertNotIn("\r", em_state["inbox"]["a575761db817"]["references"])
        self.assertNotIn("\n", em_state["inbox"]["a575761db817"]["references"])
        self.assertEqual(tb[0]["status"], "TODO")
        self.assertNotIn("[ARAHAN RAKA]", tb[0]["instruction"])
        self.assertEqual(tb[1]["status"], "TODO")
        self.assertEqual(tb[2]["status"], "GAGAL")
        self.assertEqual(len(rep["checks"]["recoveredTasks"]), 2)

    def test_agy_multi_account_usage_and_rotation(self):
        tsv = (
            "Gemini Models\tWeekly Limit Remaining\t48%\t2099-12-20T01:42:51Z\n"
            "Gemini Models\tFive Hour Limit Remaining\t0%\t2099-12-13T16:26:54Z\n"
            "Claude and GPT models\tWeekly Limit Remaining\t50%\t2099-12-20T09:22:08Z\n"
            "Claude and GPT models\tFive Hour Limit Remaining\t100%\t\n"
        )
        u = server._parse_agy_usage_output(tsv)
        self.assertEqual((u["gemini5hPct"], u["geminiWeekPct"], u["claude5hPct"]), (0, 48, 100))
        old_q = dict(server._AGY_PROFILE_QUOTA)
        old_c = dict(server._AGY_PROFILES_STATUS_CACHE)
        try:
            server._AGY_PROFILE_QUOTA.clear()
            server._AGY_PROFILES_STATUS_CACHE.clear()
            with _Patch(
                load_agy_accounts_registry=lambda: {
                    "activeProfileId": "default",
                    "profiles": [{"id": "default", "label": "Akun 1"}, {"id": "acct_2", "label": "Akun 2"}],
                },
                _resolve_agy_bin=lambda: __file__,
                _probe_agy_profile=lambda pid, **k: {"id": pid, "ok": True, "email": f"{pid}@gmail.com"},
            ):
                server._AGY_PROFILES_STATUS_CACHE["default"] = {"ok": True}
                server._AGY_PROFILES_STATUS_CACHE["acct_2"] = {"ok": True}
                server._sync_profile_quota_from_usage("default", u)
                # For gemini-* models, default is 0% (on cooldown), so acct_2 is picked automatically!
                self.assertEqual(server._ordered_agy_profiles_for_model("gemini-4-neon-high"), ["acct_2"])
                # For claude-* models via Antigravity, default still has 100% quota so default stays first!
                self.assertEqual(server._ordered_agy_profiles_for_model("claude-sonnet-5-5-high"), ["default", "acct_2"])
        finally:
            server._AGY_PROFILE_QUOTA.clear()
            server._AGY_PROFILE_QUOTA.update(old_q)
            server._AGY_PROFILES_STATUS_CACHE.clear()
            server._AGY_PROFILES_STATUS_CACHE.update(old_c)

    def test_atelier_checkpoint_and_rest_parking(self):
        with tempfile.TemporaryDirectory() as tmp_ckpt, tempfile.TemporaryDirectory() as work1, tempfile.TemporaryDirectory() as work2:
            os.makedirs(os.path.join(work1, "assets"), exist_ok=True)
            with open(os.path.join(work1, "master.html"), "w", encoding="utf-8") as f:
                f.write("<html>turn2</html>")
            with open(os.path.join(work1, "assets", "orn.svg"), "w", encoding="utf-8") as f:
                f.write("<svg></svg>")
            with _Patch(ATELIER_CHECKPOINTS_DIR=tmp_ckpt):
                server._save_atelier_checkpoint("candi-gateway", work1, 2, [{"round": 1}, {"round": 2}], "Perbaiki seksi rsvp")
                loaded = server._load_atelier_checkpoint("candi-gateway", work2)
                self.assertEqual(loaded["turn"], 2)
                self.assertEqual(loaded["nextMessage"], "Perbaiki seksi rsvp")
                self.assertEqual(open(os.path.join(work2, "master.html"), encoding="utf-8").read(), "<html>turn2</html>")
                self.assertTrue(os.path.isfile(os.path.join(work2, "assets", "orn.svg")))

        tb = [{"id": "t_idle", "status": "IN_PROGRESS", "detail": "Vino mengerjakan"}]
        ws = {"officeOff": True, "busyAgentIds": [], "liveStepStatus": "🔎 Bima meriset", "agentWorkStates": {"13": "WORKING"}}
        patches = []
        with _Patch(
            load_taskboard=lambda: tb,
            save_taskboard=lambda x: None,
            load_world_state=lambda: ws,
            update_world_state=lambda p: patches.append(p),
        ):
            parked = server.park_idle_tasks_for_office_rest()
        self.assertEqual(parked, 1)
        self.assertEqual(tb[0]["status"], "TODO")
        self.assertIn("istirahat", tb[0]["detail"])
        self.assertEqual(patches[0]["liveStepStatus"], "")
        self.assertEqual(patches[0]["replaceAgentWorkStates"]["13"], "RESTING")

    def test_async_chat_job_and_3d_office_autoscaling_hooks(self):
        jid = server._start_async_chat_job(lambda: {"reply": "Siap CEO, laporan selesai.", "roster": []})
        deadline = time.time() + 3.0
        job = server.get_async_chat_job(jid)
        while job and job.get("status") == "running" and time.time() < deadline:
            time.sleep(0.02)
            job = server.get_async_chat_job(jid)
        self.assertIsNotNone(job)
        self.assertEqual(job["status"], "done")
        self.assertEqual(job["payload"]["reply"], "Siap CEO, laporan selesai.")

        html_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "index.html")
        with open(html_path, encoding="utf-8") as f:
            ui_src = f.read()
        for hook in ("postChatAsyncWithPolling", "rebuildMessDormitoryForCount", "clearAllAgentDesks", "computeMessBedCoords"):
            self.assertIn(hook, ui_src)
        self.assertNotIn("ROOM_VIEWS", ui_src)

        jsc = "/System/Library/Frameworks/JavaScriptCore.framework/Versions/Current/Helpers/jsc"
        three_path = os.path.join(os.path.dirname(html_path), "three.min.js")
        if os.path.exists(jsc) and os.path.exists(three_path):
            import re as _re
            import subprocess as _sp
            with open(three_path, encoding="utf-8") as f_three:
                three_js = f_three.read()
            scripts = _re.findall(r"<script\b[^>]*>(.*?)</script>", ui_src, _re.S | _re.I)
            main_script = max(scripts, key=len)
            harness = """
function makeMockEl(tag) {
  return new Proxy({
    tagName: tag || "DIV", style: {}, dataset: {},
    classList: { add(){}, remove(){}, toggle(){}, contains(){ return false; } },
    children: [], innerHTML: "", textContent: "", value: "", checked: false,
    width: 800, height: 600, clientWidth: 1280, clientHeight: 720, offsetWidth: 1280, offsetHeight: 720,
    appendChild(c){ return c; }, removeChild(c){ return c; }, remove(){},
    setAttribute(){}, getAttribute(){ return null; }, addEventListener(){}, removeEventListener(){},
    querySelector(){ return makeMockEl("DIV"); }, querySelectorAll(){ return []; },
    getBoundingClientRect(){ return { left:0, top:0, right:100, bottom:100, width:100, height:100 }; },
    getContext(type){
      if (type && type.includes("webgl")) return null;
      return new Proxy({
        measureText(){ return { width: 50 }; },
        createLinearGradient(){ return { addColorStop(){} }; },
        createRadialGradient(){ return { addColorStop(){} }; },
      }, { get(t, p){ return p in t ? t[p] : function(){}; } });
    }
  }, { get(t, p){ return p in t ? t[p] : function(){}; }, set(t, p, v){ t[p] = v; return true; } });
}
globalThis.window = globalThis; globalThis.self = globalThis;
globalThis.addEventListener = function(){}; globalThis.removeEventListener = function(){};
globalThis.innerWidth = 1280; globalThis.innerHeight = 720; globalThis.devicePixelRatio = 1;
globalThis.location = { protocol: "http:", host: "localhost:8484", hostname: "localhost", port: "8484", pathname: "/", search: "", hash: "", href: "http://localhost:8484/" };
globalThis.history = { replaceState(){}, pushState(){} };
globalThis.navigator = { clipboard: { writeText(){ return Promise.resolve(); } }, userAgent: "Mozilla/5.0" };
globalThis.localStorage = { _d:{}, getItem(k){ return this._d[k] || null; }, setItem(k,v){ this._d[k]=String(v); }, removeItem(k){ delete this._d[k]; } };
globalThis.sessionStorage = globalThis.localStorage;
globalThis.URLSearchParams = class { constructor(){} get(){ return null; } has(){ return false; } toString(){ return ""; } };
globalThis.requestAnimationFrame = function(){ return 1; }; globalThis.cancelAnimationFrame = function(){};
globalThis.setTimeout = function(){ return 1; }; globalThis.clearTimeout = function(){};
globalThis.setInterval = function(){ return 1; }; globalThis.clearInterval = function(){};
globalThis.fetch = function(){ return Promise.resolve({ ok: true, status: 200, json(){ return Promise.resolve({ ok: true }); }, text(){ return Promise.resolve(""); } }); };
globalThis.EventSource = class { constructor(){} addEventListener(){} close(){} };
globalThis.WebSocket = class { constructor(){} addEventListener(){} close(){} send(){} };
globalThis.ResizeObserver = class { observe(){} disconnect(){} };
globalThis.MutationObserver = class { observe(){} disconnect(){} };
globalThis.AudioContext = class {}; globalThis.webkitAudioContext = class {};
globalThis.Image = class {}; globalThis.Blob = class {};
globalThis.URL = { createObjectURL(){ return "blob:1"; }, revokeObjectURL(){} };
globalThis.confirm = () => true; globalThis.alert = () => {}; globalThis.prompt = () => "";
globalThis.performance = { now: () => 100 };
globalThis.document = {
  body: makeMockEl("BODY"), documentElement: makeMockEl("HTML"), head: makeMockEl("HEAD"),
  getElementById(){ return makeMockEl("DIV"); }, createElement(tag){ return makeMockEl(tag); },
  createElementNS(ns, tag){ return makeMockEl(tag); }, querySelector(){ return makeMockEl("DIV"); },
  querySelectorAll(){ return []; }, addEventListener(){}, removeEventListener(){}
};
"""
            override_webgl = """
THREE.WebGLRenderer = function() {
  return { domElement: makeMockEl("CANVAS"), shadowMap: { enabled: false, type: 0 }, setSize(){}, setPixelRatio(){}, setClearColor(){}, render(){}, dispose(){} };
};
"""
            with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as tf:
                tf.write(harness + "\n" + three_js + "\n" + override_webgl + "\n" + main_script + '\nprint("JSC_BOOT_OK:" + MESS_BEDS.length);\n')
                js_path = tf.name
            try:
                res = _sp.run([jsc, js_path], capture_output=True, text=True, timeout=15)
                self.assertEqual(res.returncode, 0, f"index.html JS runtime boot failed: {res.stdout} {res.stderr}")
                self.assertIn("JSC_BOOT_OK:12", res.stdout)
            finally:
                try:
                    os.unlink(js_path)
                except OSError:
                    pass


class TelegramAndChatFormattingTests(unittest.TestCase):
    def test_markdown_to_telegram_html_converts_reports_safely(self):
        md = (
            "### Ringkasan Mingguan\n"
            "Status **SEHAT** untuk `POST_PACKAGE` dan _promo_akhir_.\n\n"
            "| Dept | Selesai |\n"
            "|---|---|\n"
            "| SOCIAL | 7 |\n"
            "| GROWTH | 3 |\n\n"
            "- Item pertama\n"
            "* Item kedua\n"
            "> Catatan penting <tag>\n"
            "[Buka HQ](https://luxvite.id/hq)"
        )
        out = server._markdown_to_telegram_html(md)
        self.assertIn("<b>Ringkasan Mingguan</b>", out)
        self.assertIn("<b>SEHAT</b>", out)
        self.assertIn("<code>POST_PACKAGE</code>", out)
        self.assertIn("<i>promo_akhir</i>", out)
        self.assertIn("• Dept: SOCIAL · Selesai: 7", out)
        self.assertIn("• Item pertama", out)
        self.assertIn("• Item kedua", out)
        self.assertIn("<i>│ Catatan penting &lt;tag&gt;</i>", out)
        self.assertIn('<a href="https://luxvite.id/hq">Buka HQ</a>', out)
        # Snake case tidak terpotong jadi italic
        self.assertNotIn("<i>PACKAGE</i>", out)

    def test_split_telegram_chunks_respects_paragraphs(self):
        p1 = "Paragraf satu. " * 20
        p2 = "Paragraf dua. " * 20
        chunks = server._split_telegram_chunks(f"{p1}\n\n{p2}", limit=350)
        self.assertEqual(len(chunks), 2)
        self.assertTrue(chunks[0].startswith("Paragraf satu."))
        self.assertTrue(chunks[1].startswith("Paragraf dua."))

    def test_web_chat_renderer_supports_tables_and_no_whitespace_pre_line(self):
        with open(os.path.join(os.path.dirname(server.__file__), "index.html"), encoding="utf-8") as f:
            html = f.read()
        self.assertIn("function _formatChatInlineMarkdown(", html)
        self.assertNotIn('<div class="whitespace-pre-line select-text space-y-1">${renderRichMarkdown(m.text)}</div>', html)
        self.assertIn('<div class="select-text space-y-2 leading-relaxed break-words">${renderRichMarkdown(m.text)}</div>', html)

    def test_telegram_room_resolution_and_slash_commands(self):
        cleo = server._resolve_telegram_agent("cleo")
        self.assertIsNotNone(cleo)
        self.assertEqual(cleo["name"], "Cleo")
        self.assertIn("Town Hall", server._describe_telegram_room("TOWNHALL"))
        self.assertIn("SOCIAL", server._describe_telegram_room("DEPT_SOCIAL"))
        self.assertIn("Cleo", server._describe_telegram_room(str(cleo["id"])))

        dispatched = []
        sent = []
        dismissed = []
        cfg = {"botToken": "tok", "chatId": "12345"}

        class _SyncThread:
            def __init__(self, target=None, args=(), kwargs=None, daemon=None):
                self._t, self._a, self._k = target, args, (kwargs or {})
            def start(self):
                self._t(*self._a, **self._k)

        with _Patch(
            send_telegram_message=lambda text, **k: sent.append(text) or {"ok": True},
            _dispatch_telegram_chat=lambda txt, room_key=None: dispatched.append((txt, room_key)),
            _apply_ceo_dismiss_to_work=lambda **k: dismissed.append(k),
        ):
            orig_thread = server.threading.Thread
            server.threading.Thread = _SyncThread
            try:
                for text in (
                    "Halo Raka, bagaimana omzet hari ini?",
                    "/rapat Evaluasi target minggu ini",
                    "/dept SOCIAL Cek jadwal Reels",
                    "/chat cleo Siapkan 3 slide promo",
                    "/bubar",
                    "/tim",
                    "/tugas",
                    "/acc",
                    "/tidak_ada",
                ):
                    upd = {"message": {"chat": {"id": 12345}, "text": text}}
                    server._handle_telegram_incoming_update(upd, cfg)
            finally:
                server.threading.Thread = orig_thread

        self.assertEqual(dispatched, [
            ("Halo Raka, bagaimana omzet hari ini?", str(server.hq_team.GM_ID)),
            ("Evaluasi target minggu ini", "TOWNHALL"),
            ("Cek jadwal Reels", "DEPT_SOCIAL"),
            ("Siapkan 3 slide promo", str(cleo["id"])),
        ])
        self.assertEqual(len(dismissed), 1)
        self.assertTrue(any("Daftar Karyawan Live" in s for s in sent))
        self.assertTrue(any("Task" in s for s in sent))
        self.assertTrue(any("tidak dikenal" in s for s in sent))

    def test_model_down_alert_distinguishes_configured_fallback_vs_autopick(self):
        alerts = []
        with _Patch(
            load_model_health_cache=lambda: {},
            save_model_health_cache=lambda c: None,
            load_saved_config=lambda: {"default_fallback_model": "luxvite-team"},
            load_token_saver_config=lambda: {"autoFallbackEnabled": True, "globalFallbackModel": ""},
            notify_telegram_alert=lambda key, text, cooldown_sec=1800: alerts.append(text),
        ):
            server.record_model_health_event("Gemini 4 Hydrogen (XHigh)", False, error="429 quota")
        self.assertEqual(len(alerts), 1)
        self.assertIn("Model Cadangan (`luxvite-team`)", alerts[0])
        self.assertIn("Auto-Pick model sehat", alerts[0])

    def test_three_stage_fallback_main_then_configured_then_autopick(self):
        tried = []
        saved_cfg = {
            "default_fallback_model": "luxvite-team",
            "models": [
                {"id": "luxvite-team", "endpoint": "http://localhost:20128/v1", "apiKey": ""},
                {"id": "backup-flash", "endpoint": "http://localhost:20128/v1", "apiKey": "k"},
            ],
        }
        ts_cfg = {"autoFallbackEnabled": True, "globalFallbackModel": ""}

        def _fake_provider(cand, ep, key, *a, **k):
            tried.append((cand, ep))
            if cand == "backup-flash":
                return "ok dari auto-pick", "API (backup-flash)"
            raise RuntimeError(f"{cand} down")

        with _Patch(
            LLM_RETRY_PAUSE_SEC=0,
            load_saved_config=lambda: saved_cfg,
            load_token_saver_config=lambda: ts_cfg,
            load_model_health_cache=lambda: {},
            save_model_health_cache=lambda c: None,
            notify_telegram_alert=lambda *a, **k: None,
            _run_single_llm_provider=_fake_provider,
            AGY_AUTH_SESSION={"verified": False},
        ):
            reply, engine = server.run_agent_llm_unified("Gemini 4 Hydrogen (XHigh)", "", "", "sys", [], "halo", agent_id=17)
        self.assertEqual(reply, "ok dari auto-pick")
        self.assertIn("Auto-Pick", engine)
        self.assertEqual([c for c, _ in tried], [
            "Gemini 4 Hydrogen (XHigh)", "luxvite-team",
            "Gemini 4 Hydrogen (XHigh)", "luxvite-team",
            "backup-flash",
        ])

    def test_social_queue_tool_and_live_status_line(self):
        import json
        fake_q = [
            {"id": "post_1", "status": "SIAP_POSTING", "format": "carousel", "title": "Promo Mitra WO"},
            {"id": "reel_2", "status": "SIAP_DIPAKAI", "format": "reel", "title": "Teaser Undangan"},
        ]
        with _Patch(
            load_content_queue=lambda: fake_q,
            hq_social=type("S", (), {
                "load_config": staticmethod(lambda: {}),
                "platform_status": staticmethod(lambda c: {k: {"connected": False, "account": ""} for k in ("instagram", "facebook", "threads", "tiktok")}),
                "platform_blocked": staticmethod(lambda c, p: False),
            }),
        ):
            line = server.social_live_status_line()
            self.assertIn("SIAP_POSTING=1", line)
            self.assertIn("post_1", line)
            ok, raw = server.social_tool("queue", {"status": "SIAP_POSTING"}, 10, "Raka", "TOWNHALL")
            self.assertTrue(ok)
            data = json.loads(raw)
            self.assertEqual(data["count"], 1)
            self.assertEqual(data["items"][0]["id"], "post_1")

    def test_create_social_week_plan_retries_invalid_json_and_accepts_array(self):
        import datetime as _dt
        d1 = (_dt.date.today() + _dt.timedelta(days=1)).isoformat()
        calls = []

        def _fake_llm(*a, **k):
            calls.append(1)
            if len(calls) == 1:
                return "Berikut rencana 7 hari versi teks biasa tanpa JSON.", "FAKE"
            return f'[{{"date":"{d1}","format":"carousel","angle":"Sudut khusus","metric":"pendaftar","postTime":"19:00"}}]', "FAKE"

        with _Patch(
            load_content_queue=lambda: [],
            call_remote_mcp_tool=lambda *a, **k: {"ok": True, "result": {"themes": []}},
            _resolve_agent_model_creds=lambda aid: ("m", "", ""),
            build_business_targets_block=lambda: "",
            output_feedback_block=lambda *a: "",
            run_agent_llm_unified=_fake_llm,
            dept_quota_status=lambda d: {"target": 7, "passed": 0},
            load_taskboard=lambda: [],
            save_taskboard=lambda tb: None,
            bump_world_chat_version=lambda **k: None,
            resume_in_progress_tasks=lambda: None,
        ):
            res = server.create_social_week_plan()
        self.assertTrue(res.get("ok"), res)
        self.assertEqual(len(calls), 2)
        self.assertEqual(len(res.get("tasks") or []), 1)

    def test_auto_rotate_dept_backlog_unlocks_department_without_ceo_click(self):
        cq = [
            {"id": f"item_{i}", "dept": "ADMIN", "status": "SIAP_DIPAKAI", "createdAt": f"2026-12-{10 + i:02d}"}
            for i in range(12)
        ]
        saved = []
        with _Patch(
            load_content_queue=lambda: cq,
            save_content_queue=lambda data: saved.append(data),
        ):
            archived = server.auto_rotate_dept_backlog("ADMIN")
        self.assertEqual(archived, 6)  # limit=8 -> keep_cap=6, 12-6=6 diarsipkan
        self.assertEqual(sum(1 for x in cq if x["status"] == "SIAP_DIPAKAI"), 6)
        self.assertEqual(sum(1 for x in cq if x["status"] == "ARSIP"), 6)
        self.assertEqual(len(saved), 1)

    def test_rmcp_circuit_breaker_skips_prefetch_when_cooling(self):
        calls = []
        server._RMCP_FAIL_CACHE["ts"] = time.time()
        try:
            with _Patch(
                get_public_remote_mcp_config=lambda: {"connected": True, "servers": []},
                call_remote_mcp_tool=lambda *a, **k: calls.append(a) or {"ok": False},
                build_obsidian_memory_context=lambda **k: ("", []),
                load_authorized_folders=lambda: [],
                load_local_stdio_mcps=lambda: [],
                social_live_status_line=lambda: "",
                competitor_watchlist=lambda: [],
            ):
                server.build_dynamic_mcp_context_with_trace("cek status server dan keuangan", room="ADMIN", agent_id=10)
            self.assertEqual(calls, [])
        finally:
            server._RMCP_FAIL_CACHE["ts"] = 0.0

    def test_social_archive_tool_updates_queue_status(self):
        cq = [{"id": "q_old_1", "dept": "SOCIAL", "status": "SIAP_DIPAKAI"}]
        saved = []
        with _Patch(
            load_content_queue=lambda: cq,
            save_content_queue=lambda data: saved.append(data),
        ):
            ok, msg = server.social_tool("archive", {"queueId": "q_old_1", "status": "ARSIP"}, 10, "Raka", "ADMIN")
        self.assertTrue(ok, msg)
        self.assertEqual(cq[0]["status"], "ARSIP")
        self.assertEqual(len(saved), 1)


class SkillSelfServiceTextMatchesRealFlow(unittest.TestCase):
    """Staf tidak boleh disuruh menunggu CEO untuk skill: usulan diputuskan kepala departemen (lihat pick_approval_reviewer)."""

    def _ctx(self, skills):
        from unittest import mock
        with mock.patch.object(server, "list_all_hq_skills", return_value=skills):
            return server.build_skills_context_for_agent("halo", room="SOCIAL", agent_id=17)[0]

    def _assert_real_flow(self, text):
        self.assertIn("KEMAMPUAN SKILL MANDIRI", text)
        self.assertNotIn("WAJIB PERSETUJUAN CEO", text)
        self.assertNotIn("usulkan ke CEO", text)
        self.assertNotIn("Setelah CEO menyetujui", text)
        self.assertIn("tanpa menunggu CEO", text)
        self.assertIn("kepala departemen", text)
        self.assertIn("jangan melaporkannya sudah aktif", text)

    def test_text_when_no_skill_is_eligible(self):
        self._assert_real_flow(self._ctx([]))

    def test_text_when_skills_exist(self):
        sk = {"slug": "x-skill", "name": "X Skill", "description": "contoh skill uji", "enabled": True,
              "scope": "ALL", "depts": [], "agentIds": [], "triggers": [], "absPath": os.devnull}
        self._assert_real_flow(self._ctx([sk]))


class QuotaCodes(unittest.TestCase):
    def test_dept_quota_reports_reason_code(self):
        q = hq_team.dept_quota("FINANCE", [], active_tasks=1, backlog=0)
        self.assertFalse(q["open"])
        self.assertEqual(q["code"], "target")
        ev_pass = [ev("t0", 29, "PASS", dept="FINANCE")]
        self.assertTrue(hq_team.dept_quota("FINANCE", ev_pass, active_tasks=0, backlog=0)["open"])  # target = minimum
        q2 = hq_team.dept_quota("FINANCE", [], active_tasks=0, backlog=99)
        self.assertEqual(q2["code"], "backlog")
        q3 = hq_team.dept_quota("FINANCE", [], active_tasks=0, backlog=0)
        self.assertTrue(q3["open"])
        self.assertEqual(q3["code"], "")


class ContentCalendarKeepsItselfFilled(unittest.TestCase):
    """Kalender konten dicek tiap putaran autopilot (jeda 2 jam) dan diulang bila gagal, bukan sekali sehari."""

    def setUp(self):
        server._CALENDAR_STATE["last"] = 0.0
        server._CALENDAR_STATE["checked"] = 0.0
        self.calls = []

    def _patched(self, due=True, result=None, paused=False):
        def fake_plan(*a, **k):
            self.calls.append(1)
            return result or {"ok": True, "summary": "x"}
        return _Patch(social_week_plan_due=lambda: due, create_social_week_plan=fake_plan, _office_paused=lambda: paused)

    def test_runs_when_due(self):
        with self._patched():
            res = server.maybe_extend_content_calendar(now=1_000_000.0)
        self.assertTrue(res["ok"])
        self.assertEqual(len(self.calls), 1)

    def test_not_when_calendar_is_covered_or_office_paused(self):
        with self._patched(due=False):
            self.assertIsNone(server.maybe_extend_content_calendar(now=1_000_000.0))
        with self._patched(paused=True):
            self.assertIsNone(server.maybe_extend_content_calendar(now=1_000_000.0))
        self.assertEqual(self.calls, [])

    def test_cooldown_then_retry_same_day_after_failure(self):
        with self._patched(result={"ok": False, "error": "model down"}):
            server.maybe_extend_content_calendar(now=1_000_000.0)
            self.assertIsNone(server.maybe_extend_content_calendar(now=1_000_000.0 + 600))  # masih jeda
            server.maybe_extend_content_calendar(now=1_000_000.0 + server.CALENDAR_RECHECK_SEC + 1)  # coba lagi hari yang sama
        self.assertEqual(len(self.calls), 2)

    def test_autopilot_loop_calls_it(self):
        import inspect
        self.assertIn("maybe_extend_content_calendar", inspect.getsource(server._run_gm_autopilot_background_loop))


class StrategyDrivesWork(unittest.TestCase):
    """Tim strategis menetapkan target sendiri, hambatan wajib disertai jalan keluar, dan kondisi sistem masuk ke rapat."""

    def setUp(self):
        self._tmp = tempfile.mkdtemp(prefix="hq-strat-")
        self._p = _Patch(BUSINESS_TARGETS_FILE=os.path.join(self._tmp, "business_targets.json"))
        self._p.__enter__()

    def tearDown(self):
        self._p.__exit__(None, None, None)
        shutil.rmtree(self._tmp, ignore_errors=True)

    def test_meeting_sets_targets_when_none_exist(self):
        with _Patch(load_business_targets=lambda: {}, load_target_plan=lambda: {}):
            kind, reason = server.target_meeting_due({"autoMeeting": True})
        self.assertEqual(kind, "penetapan")
        self.assertIn("tim strategis", reason)

    def test_no_penetapan_when_targets_exist(self):
        with _Patch(load_business_targets=lambda: {"targets": {"newSignups7d": 50}, "updatedAt": "2026-12-01 10:00:00"},
                    load_target_plan=lambda: {"month": time.strftime("%Y-%m"), "weekKey": time.strftime("%G-W%V"),
                                              "targetsUpdatedAt": "2026-12-01 10:00:00", "createdTs": time.time()}):
            kind, _ = server.target_meeting_due({"autoMeeting": True})
        self.assertIsNone(kind)

    def test_team_targets_saved_only_when_empty_and_never_override_ceo(self):
        saved = server.save_team_targets_if_empty({"businessTargets": {"newSignups7d": "40", "revenueMonth": 5000000, "bogus": 9, "paidOrdersMonth": -3}})
        self.assertEqual(saved, {"newSignups7d": 40, "revenueMonth": 5000000})
        data = server.load_business_targets()
        self.assertEqual(data["setBy"], "tim")
        # sudah ada target (dari CEO atau rapat sebelumnya): tidak ditimpa
        self.assertIsNone(server.save_team_targets_if_empty({"businessTargets": {"newSignups7d": 999}}))
        self.assertEqual(server.load_business_targets()["targets"]["newSignups7d"], 40)

    def test_team_targets_ignored_when_gm_gave_none(self):
        self.assertIsNone(server.save_team_targets_if_empty({"summary": "x"}))
        self.assertEqual(server.load_business_targets(), {})

    def test_targets_block_no_longer_says_ceo_must_set_them(self):
        with _Patch(fetch_business_progress=lambda force=False: {"metrics": [{"key": "newSignups7d", "label": "Pendaftar", "target": None, "actual": 3, "percent": None}], "errors": []}):
            block = server.build_business_targets_block()
        self.assertNotIn("DARI CEO", block)
        self.assertNotIn("belum ditetapkan CEO", block)

    def test_obstacle_rule_demands_a_way_out(self):
        rule = server.STRATEGY_OBSTACLE_RULE
        self.assertIn("HAMBATAN", rule)
        self.assertIn("JALAN KELUAR", rule)
        self.assertIn("akses akun", rule)  # hanya ini yang boleh dinaikkan ke CEO
        import inspect
        for fn in (server.run_target_meeting, server.run_auto_coordination_meeting, server.run_autonomous_department_self_plan):
            self.assertIn("STRATEGY_OBSTACLE_RULE", inspect.getsource(fn), fn.__name__)

    def test_conditions_text_lists_real_blockers(self):
        with _Patch(social_live_status_line=lambda: "Instagram: token kedaluwarsa",
                    check_daily_token_budget=lambda: {"exceeded": True, "usedTodayTokens": 3_000_000, "dailyTokenBudget": 2_000_000}):
            server._MODEL_OUTAGE["until"] = time.time() + 1800
            server._MODEL_OUTAGE["reason"] = "router mati"
            try:
                txt = server.strategy_conditions_text()
            finally:
                server._MODEL_OUTAGE["until"] = 0.0
                server._MODEL_OUTAGE["reason"] = ""
        self.assertIn("token kedaluwarsa", txt)
        self.assertIn("router mati", txt)
        self.assertIn("anggaran token", txt.lower())

    def test_conditions_text_names_departments_held_back(self):
        def fake_quota(d, tb=None):
            if d == "THEMES":
                return {"open": False, "code": "stuck", "reason": "9 tugas revisi/gagal belum selesai"}
            return {"open": True, "code": "", "reason": ""}
        with _Patch(social_live_status_line=lambda: "", check_daily_token_budget=lambda: {}, dept_quota_status=fake_quota):
            txt = server.strategy_conditions_text()
        self.assertIn("THEMES tertahan", txt)
        self.assertIn("jalan keluar", txt)
        self.assertNotIn("FINANCE tertahan", txt)


if __name__ == "__main__":
    unittest.main()
