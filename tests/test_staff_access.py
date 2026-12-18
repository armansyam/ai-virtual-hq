"""Uji perbaikan hambatan akses staf (17 Des 2026): publish per platform, bukti publish, isi file hasil untuk pemeriksa,
hasil alat yang dipendekkan per item, baca berkas bersambung, dan letak catatan terkait.
Jalankan: python3 -m unittest discover -s tests"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("APP_DATA_DIR", tempfile.mkdtemp(prefix="hq-test-"))
import server  # noqa: E402
import hq_team  # noqa: E402


class Stubbed(unittest.TestCase):
    def setUp(self):
        self.saved = {}

    def tearDown(self):
        for name, fn in self.saved.items():
            setattr(server, name, fn)

    def stub(self, name, fn):
        self.saved.setdefault(name, getattr(server, name))
        setattr(server, name, fn)


class ToolResultsKeepWholeItems(Stubbed):
    def test_long_json_list_is_cut_per_item_with_an_honest_note(self):
        data = {"ok": True, "result": {"themes": [{"id": f"tema-{i}", "desc": "x" * 300} for i in range(46)]}}
        out = server.fit_tool_text(json.dumps(data), 4000)
        self.assertLessEqual(len(out), 4000)
        parsed = json.loads(out)
        themes = parsed["result"]["themes"]
        shown = [t for t in themes if "id" in t]
        self.assertGreater(len(shown), 0)
        self.assertIn(f"{46 - len(shown)} dari 46 item tidak ditampilkan", themes[-1]["_catatan"])

    def test_plain_text_cut_says_so(self):
        out = server.fit_tool_text("baris log\n" * 1000, 500)
        self.assertLessEqual(len(out), 500)
        self.assertIn("[DATA TERPOTONG:", out)

    def test_cutting_data_is_not_counted_as_saving(self):
        self.stub("load_token_saver_config", lambda: {"compressToolOutput": True})
        recorded = []
        self.stub("record_token_usage", lambda *a, **k: recorded.append(k))
        compact = json.dumps([{"id": i, "v": "y" * 200} for i in range(100)], separators=(",", ":"))
        out, saved = server.compress_tool_output_text(compact, max_chars=3000)
        self.assertEqual(saved, 0)
        self.assertEqual(recorded, [])
        self.assertIn("item tidak ditampilkan", out)

    def test_social_queue_listing_stays_valid_json(self):
        items = [{"id": f"post_{i}", "status": "SIAP_POSTING", "title": "Judul konten panjang " * 4, "format": "carousel"} for i in range(40)]
        self.stub("load_content_queue", lambda: items)
        ok, msg = server.social_tool("queue", {"status": "SIAP_POSTING"}, 17, "Senna", "SOCIAL")
        self.assertTrue(ok, msg)
        json.loads(msg)
        self.assertLessEqual(len(msg), server.SOCIAL_RESULT_MAX_CHARS)


class FolderReadInChunks(Stubbed):
    def setUp(self):
        super().setUp()
        self.root = tempfile.mkdtemp(prefix="hq-folder-")
        os.makedirs(os.path.join(self.root, "memory", "deliverables"))
        self.note = os.path.join(self.root, "memory", "deliverables", "catatan.md")
        with open(self.note, "w", encoding="utf-8") as f:
            f.write("".join(f"{i:05d}\n" for i in range(3000)))
        self.stub("load_authorized_folders", lambda: [{"id": "fld_test", "label": "HQ", "path": self.root,
                                                       "permission": "read", "enabled": True, "exists": True}])

    def test_agent_reads_a_long_file_piece_by_piece(self):
        first = server.execute_local_folder_action("read", "fld_test", "memory/deliverables/catatan.md", chunk_chars=6500)
        self.assertEqual(first["totalChars"], 18000)
        self.assertEqual(first["nextOffset"], 6500)
        last = server.execute_local_folder_action("read", "fld_test", "memory/deliverables/catatan.md",
                                                  offset=first["nextOffset"] * 2, chunk_chars=6500)
        self.assertNotIn("nextOffset", last)
        self.assertTrue(last["content"].endswith("02999\n"))
        bad = server.execute_local_folder_action("read", "fld_test", "memory/deliverables/catatan.md", offset="x", chunk_chars=6500)
        self.assertEqual(bad["offset"], 0)

    def test_dashboard_read_keeps_its_old_size(self):
        res = server.execute_local_folder_action("read", "fld_test", "memory/deliverables/catatan.md")
        self.assertEqual(len(res["content"]), 18000)

    def test_related_note_points_to_the_real_file(self):
        self.assertEqual(server._authorized_ref_for_path(self.note), ("fld_test", "memory/deliverables/catatan.md"))
        self.assertIsNone(server._authorized_ref_for_path("/etc/hosts"))


class CheckerSeesTheSavedFile(Stubbed):
    def test_result_file_content_and_system_marks_reach_the_checker(self):
        rel = "content-queue/20261217-000000-uji/uji.md"
        os.makedirs(os.path.join(server.DATA_DIR, os.path.dirname(rel)), exist_ok=True)
        with open(os.path.join(server.DATA_DIR, rel), "w", encoding="utf-8") as f:
            f.write("# Activation kit\n10 blok WA siap kirim.")
        p_out = ("Laporan panjang " * 600 + "\n✅ Ini tulisan staf sendiri\n"
                 f"✅ File hasil kerja tersimpan: `{rel}` — antrean Siap dipakai CEO.")
        block = server.qa_result_evidence(p_out)
        self.assertIn("10 blok WA siap kirim.", block)
        self.assertIn(f"✅ File hasil kerja tersimpan: `{rel}`", block.split("ISI FILE")[0])
        self.assertNotIn("Ini tulisan staf sendiri", block)

    def test_paths_outside_the_content_queue_are_ignored(self):
        block = server.qa_result_evidence("✅ File hasil kerja tersimpan: `content-queue/../config/social_config.json`")
        self.assertNotIn("ISI FILE", block)


class PublishToEveryPlatform(Stubbed):
    def test_one_publish_per_platform_and_proof_in_the_final_answer(self):
        calls = []
        self.stub("social_tool", lambda act, args, *a: (calls.append(args["platform"]) or True, f"Terbit di {args['platform']}: https://x/{args['platform']}"))
        self.stub("update_world_state", lambda *a, **k: None)
        tags = "".join(f'[[TOOL_CALL:{{"source":"social","action":"publish","queueId":"post_1","platform":"{p}"}}]]'
                       for p in ("instagram", "facebook", "threads", "instagram"))
        replies = [tags, "Selesai: posting ke 3 platform."]
        self.stub("run_agent_llm_unified", lambda *a, **k: (replies.pop(0), "uji"))
        out, _ = server.run_agent_with_tool_loop("m", "", "", "sys", [], "Posting ke semua platform", room="SOCIAL",
                                                 agent_id=17, agent_name="Cleo", max_steps=3)
        self.assertEqual(calls, ["instagram", "facebook", "threads"])
        for p in ("instagram", "facebook", "threads"):
            self.assertIn(f"✅ Posting {p}", out)
        self.assertTrue(hq_team.has_evidence("SOCIAL", out, "Posting ke semua platform"))

    def test_failed_publish_can_be_retried_and_is_not_proof(self):
        self.stub("social_tool", lambda act, args, *a: (False, "Konten 'salah' tidak ada di antrean"))
        self.stub("update_world_state", lambda *a, **k: None)
        replies = ['[[TOOL_CALL:{"source":"social","action":"publish","queueId":"salah","platform":"instagram"}]]', "Gagal."]
        self.stub("run_agent_llm_unified", lambda *a, **k: (replies.pop(0), "uji"))
        out, _ = server.run_agent_with_tool_loop("m", "", "", "sys", [], "Posting", room="SOCIAL", agent_id=17, agent_name="Cleo", max_steps=3)
        self.assertNotIn("✅ Posting", out)
        self.assertFalse(hq_team.has_evidence("SOCIAL", out, "Posting"))


ROOM_TOOLS = {  # salinan uji koneksi per ruangan di homelab, 17 Des 2026
    "ADMIN": ["luxvite_check_custom_domain_dns", "luxvite_get_packages_and_settings", "luxvite_list_themes_catalog", "luxvite_search_invitations"],
    "FINANCE": ["luxvite_get_business_kpi_report", "luxvite_get_coupon_rules", "luxvite_get_finance_report", "luxvite_get_platform_health"],
    "GROWTH": ["luxvite_get_business_kpi_report", "luxvite_get_coupon_rules", "luxvite_get_platform_health"],
    "SOCIAL": ["luxvite_get_coupon_rules", "luxvite_list_themes_catalog"],
    "DEFAULT": ["luxvite_get_finance_report", "luxvite_search_invitations"],
}


class TeamworkAcrossMcpKeys(Stubbed):
    def setUp(self):
        super().setUp()
        self.stub("load_remote_mcp_config", lambda: {"servers": [{"id": "luxvite", "enabled": True, "keys": {},
                  "lastTest": {r: {"ok": True, "tools": t} for r, t in ROOM_TOOLS.items()}}]})

    def test_referral_goes_to_a_room_that_has_the_tool(self):
        self.assertEqual(server.mcp_helper_for_tool("luxvite_get_coupon_rules", "ADMIN")["name"], "Senna")
        self.assertEqual(server.mcp_helper_for_tool("luxvite_get_platform_health", "ADMIN")["room"], "GROWTH")
        self.assertEqual(server.mcp_helper_for_tool("luxvite_get_finance_report", "GROWTH")["name"], "Tika")
        self.assertEqual(server.mcp_helper_for_tool("luxvite_search_invitations", "THEMES")["name"], "Raka")
        self.assertIsNone(server.mcp_helper_for_tool("luxvite_get_finance_report", "FINANCE"))

    def test_denied_tool_points_to_the_right_colleague(self):
        self.stub("update_world_state", lambda *a, **k: None)
        self.stub("call_remote_mcp_tool", lambda *a, **k: {"ok": False, "error": "Akses ditolak untuk tool luxvite_get_coupon_rules"})
        prompts = []
        replies = ['[[TOOL_CALL:{"source":"remote_mcp","tool":"luxvite_get_coupon_rules","args":{}}]]', "Selesai."]
        self.stub("run_agent_llm_unified", lambda *a, **k: (prompts.append(a[5]) or replies.pop(0), "uji"))
        server.run_agent_with_tool_loop("m", "", "", "sys", [], "Cek kupon", room="ADMIN", agent_id=8, agent_name="Putri", max_steps=3)
        self.assertIn('"to":"Senna"', prompts[1])
        self.assertNotIn('"to":"Raka"', prompts[1])

    def test_colleague_gets_the_named_tool_data_with_their_own_key(self):
        calls = []
        self.stub("call_remote_mcp_tool", lambda name, args, room="", **k: calls.append((name, args, room)) or {"ok": True, "result": {"rules": [1]}})
        q = 'Mohon tarik data resmi luxvite_get_coupon_rules {"active": true} dan luxvite_create_coupon {} untuk laporan ini'
        out = server.fetch_requested_mcp_tools(q, "FINANCE")
        self.assertEqual(calls, [("luxvite_get_coupon_rules", {"active": True}, "FINANCE")])
        self.assertIn("DATA YANG DIMINTA REKAN: luxvite_get_coupon_rules (ditarik sistem dengan kunci FINANCE, berhasil)", out)
        self.assertEqual(server.fetch_requested_mcp_tools(q, "FINANCE", {"luxvite_get_coupon_rules"}), "")


class GatePartsStayWithTheirCall(Stubbed):
    def test_parts_from_another_engine_are_not_attached(self):
        self.stub("load_token_saver_config", lambda: {"promptCaching": True})
        self.stub("build_company_context_block", lambda profile=None: "")
        server.token_saver_gate("api", "Kamu Raka.", [], "Cek", live_mcp_ctx="")
        server.record_token_usage("Claude Haiku (Local Session)", "Claude Code Local (haiku)", input_tokens=50, output_tokens=5)
        self.assertNotIn("promptParts", server.load_token_saver_stats()["recentCalls"][0])
        g = server.token_saver_gate("api", "Kamu Raka.", [], "Cek", live_mcp_ctx="")
        self.assertEqual(g["parts"]["role"], len("Kamu Raka."))
        server.record_token_usage("agnes", "API (agnes)", input_tokens=50, output_tokens=5)
        self.assertEqual(server.load_token_saver_stats()["recentCalls"][0]["promptParts"]["kind"], "api")


if __name__ == "__main__":
    unittest.main()
