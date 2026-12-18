"""Uji gerbang token saver: satu jalur persiapan prompt untuk Claude Code CLI, Antigravity CLI, dan API.
Tanpa jaringan: CLI dipalsukan lewat subprocess.run, API lewat call_live_llm.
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

COMPANY = "PROFIL PERUSAHAAN AKTIF:\n- Nama Perusahaan: Luxvite\nFAKTA SISTEM LUXVITE:\n- 3 mode acara."


def facts(stamp):
    return f"FAKTA LIVE PRODUKSI (diambil {stamp}):\n- Tema aktif: 46.\n- Mode pembayaran: GATEWAY."


def staff(stamp, name="Raka"):
    return f"Kamu {name}, General Manager. Pekerjaanmu: memeriksa.\n{COMPANY}\n{facts(stamp)}\n\nATURAN KERJA:\n1. Satu hasil."


def live(queue, memory):
    return (f"KATALOG TOOL ON-DEMAND (panggil bila perlu):\n- Remote MCP `lux`: [luxvite_get_platform_health]\n"
            f"ALAT PUBLISH MEDIA SOSIAL: siap.\nANTREAN KONTEN LIVE (content-queue): SIAP_POSTING={queue}.\n"
            f"=== [OBSIDIAN MEMORY: [[00-INDEX]]] ===\n- **{memory}** · laporan terbaru\n"
            "=== [ATURAN TETAP CEO: [[ATURAN-CEO]]] ===\n- Jangan menaikkan harga.\n"
            "KATALOG SKILL AKTIF MILIKMU:\n- luxvite-standar-kerja")


class _Proc:
    def __init__(self, stdout, returncode=0, stderr=""):
        self.stdout, self.returncode, self.stderr = stdout, returncode, stderr


class GateBase(unittest.TestCase):
    def setUp(self):
        self.saved = {}
        self.stub("load_token_saver_config", lambda: {"promptCaching": True, "cliSessionReuse": True,
                                                      "compressLlmOutput": True, "lazySeniorDev": True})
        self.stub("build_company_context_block", lambda profile=None: f"{COMPANY}\n{facts('10:00')}")
        self.stub("_save_persisted_cli_sessions", lambda: None)

    def tearDown(self):
        for name, fn in self.saved.items():
            setattr(server, name, fn)

    def stub(self, name, fn):
        self.saved.setdefault(name, getattr(server, name))
        setattr(server, name, fn)


class GatePreparesPrompts(GateBase):
    def test_static_part_survives_live_data_changes(self):
        a = server.token_saver_gate("api", staff("10:00"), [], "Cek", live_mcp_ctx=live(3, "03:09"))
        b = server.token_saver_gate("api", staff("10:10"), [], "Cek", live_mcp_ctx=live(4, "03:20"))
        self.assertEqual(a["static"], b["static"])
        self.assertNotEqual(a["dynamic"], b["dynamic"])
        for moved in ("FAKTA LIVE PRODUKSI", "SIAP_POSTING=4", "03:20 "):
            self.assertIn(moved, b["dynamic"].replace("**", " "))
            self.assertNotIn(moved, b["static"].replace("**", " "))
        self.assertIn("ATURAN TETAP CEO", a["static"])
        self.assertIn("KATALOG SKILL AKTIF MILIKMU", a["static"])

    def test_agents_share_the_company_and_catalog_prefix(self):
        raka = server.token_saver_gate("claude_cli", staff("10:00", "Raka"), [], "Cek", live_mcp_ctx=live(3, "03:09"))
        senna = server.token_saver_gate("claude_cli", staff("10:00", "Senna"), [], "Cek", live_mcp_ctx=live(3, "03:09"))
        role_at = raka["static"].index("Kamu Raka")
        self.assertEqual(raka["static"][:role_at], senna["static"][:role_at])
        self.assertTrue(raka["static"].startswith("PROFIL PERUSAHAAN AKTIF"))

    def test_directives_appear_once_even_if_caller_already_added_them(self):
        sys_prompt = server.apply_token_saver_system_directives(staff("10:00"))
        g = server.token_saver_gate("claude_cli", sys_prompt, [], "Cek", live_mcp_ctx="")
        self.assertEqual(g["static"].count("MODE HEMAT OUTPUT"), 1)
        self.assertEqual(g["static"].count("MODE LAZY SENIOR DEV"), 1)

    def test_every_engine_gets_the_same_static_part(self):
        statics = {e: server.token_saver_gate(e, staff("10:00"), [], "Cek", live_mcp_ctx=live(3, "03:09"),
                                              comp_block=COMPANY)["static"]
                   for e in server.TOKEN_SAVER_ENGINES}
        self.assertEqual(len(set(statics.values())), 1, statics.keys())

    def test_history_is_windowed_and_trailing_prompt_dropped(self):
        hist = [{"role": "user" if i % 2 == 0 else "assistant", "content": f"pesan {i}"} for i in range(10)]
        hist.append({"role": "user", "content": "Cek"})
        g = server.token_saver_gate("api", "Kamu Raka.", hist, "Cek", live_mcp_ctx="", win_size=4)
        self.assertEqual([m["content"] for m in g["history"]], ["pesan 6", "pesan 7", "pesan 8", "pesan 9"])

    def test_caching_off_keeps_live_data_in_the_static_part(self):
        self.stub("load_token_saver_config", lambda: {"promptCaching": False})
        g = server.token_saver_gate("api", staff("10:00"), [], "Cek", live_mcp_ctx=live(3, "03:09"))
        self.assertEqual(g["dynamic"], "")
        self.assertIn("FAKTA LIVE PRODUKSI", g["static"])

    def test_parts_are_recorded_with_the_next_usage_event(self):
        g = server.token_saver_gate("api", staff("10:00"), [], "Cek", live_mcp_ctx=live(3, "03:09"))
        self.assertGreater(g["parts"]["live"], 0)
        self.assertEqual(g["parts"]["engine"], "API")
        server.record_token_usage("agnes-test", "API (agnes-test)", input_tokens=100, output_tokens=10)
        ev = server.load_token_saver_stats()["recentCalls"][0]
        self.assertEqual(ev["promptParts"]["engine"], "API")
        server.record_token_usage("agnes-test", "API (agnes-test)", input_tokens=100, output_tokens=10)
        self.assertNotIn("promptParts", server.load_token_saver_stats()["recentCalls"][0])


class PanelNumbersAreMeasured(GateBase):
    def test_measured_numbers_come_from_usage_events(self):
        server.reset_token_saver_stats()
        with server.TOKEN_SAVER_LOCK:
            server._save_usage_events_unlocked([])
        server.token_saver_gate("claude_cli", staff("10:00"), [], "Cek", live_mcp_ctx=live(3, "03:09"))
        server.record_token_usage("Claude Haiku (Local Session)", "Claude Code Local (haiku)", input_tokens=1000,
                                  cached_tokens=800, output_tokens=50, cli_reused=True)
        server.record_token_usage("luxvite-team", "API (luxvite-team)", input_tokens=3000, cached_tokens=0, output_tokens=150)
        server.record_token_usage("compression", "tool-compressor", saved_tokens=120)
        ms = server.token_saver_measured()
        self.assertEqual(ms["calls"], 2)
        self.assertEqual(ms["hitPct"], 20.0)
        self.assertEqual(ms["gateCalls"], 1)
        self.assertEqual(ms["cliResumePct"], 100.0)
        self.assertEqual(ms["avgOutput"], 100)
        self.assertEqual(ms["savedBySource"], {"tool-compressor": 120})
        rows = {r["kind"]: r for r in ms["engines"]}
        self.assertEqual(rows["claude_cli"]["hitPct"], 80.0)
        self.assertEqual(rows["api"]["avgPrompt"], 3000)
        self.assertNotIn("agy_cli", rows)
        self.assertIn("measured", server.get_token_saver_status())


class EnginesUseTheGate(GateBase):
    def test_api_path_sends_gate_static_and_live_data_in_last_message(self):
        sent = {}

        def fake_llm(endpoint, key, model, system, msgs, **kw):
            sent.update(system=system, msgs=msgs)
            return "ok"
        self.stub("call_live_llm", fake_llm)
        hist = [{"role": "user", "content": "halo"}, {"role": "assistant", "content": "hai"}, {"role": "user", "content": "Cek"}]
        reply, _ = server._run_single_llm_provider("luxvite-team", "http://127.0.0.1:20128/v1", "k", staff("10:00"), hist, "Cek",
                                                   live_mcp_ctx=live(3, "03:09"))
        self.assertEqual(reply, "ok")
        self.assertNotIn("FAKTA LIVE PRODUKSI", sent["system"])
        self.assertEqual(sent["system"].count("PROFIL PERUSAHAAN AKTIF"), 1)
        self.assertEqual([m["role"] for m in sent["msgs"]], ["user", "assistant", "user"])
        self.assertTrue(sent["msgs"][-1]["content"].startswith("[DATA LIVE TERBARU]"))
        self.assertTrue(sent["msgs"][-1]["content"].endswith("Cek"))

    def _claude(self, ctx):
        return server.call_local_claude_cli("Claude Haiku (Local Session)", staff("10:00"), [], "Cek", live_mcp_ctx=ctx,
                                            session_key="loop:gate")

    def test_resumed_claude_session_skips_unchanged_live_data(self):
        runs = []
        ok = json.dumps({"type": "result", "is_error": False, "result": "Siap", "session_id": "s1",
                         "usage": {"input_tokens": 5, "output_tokens": 5}})
        self.stub("find_claude_cli_bin", lambda: "/usr/local/bin/claude")
        self.stub("detect_claude_local_session", lambda force=False: {"logged_in": True})
        saved_run = server.subprocess.run
        server.subprocess.run = lambda cmd, **kw: runs.append(cmd) or _Proc(ok)
        server._CLAUDE_CLI_SESSIONS.clear()
        try:
            self._claude(live(3, "03:09"))
            self._claude(live(3, "03:09"))
            self._claude(live(4, "03:09"))
        finally:
            server.subprocess.run = saved_run
            server._CLAUDE_CLI_SESSIONS.clear()
        prompts = [c[c.index("-p") + 1] for c in runs]
        self.assertIn("DATA LIVE TERBARU", prompts[0])
        self.assertIn("--resume", runs[1])
        self.assertNotIn("DATA LIVE TERBARU", prompts[1])
        self.assertIn("SIAP_POSTING=4", prompts[2])
        self.assertEqual(len({c[c.index("--system-prompt") + 1] for c in runs}), 1)

    def test_antigravity_uses_the_gate_static_part(self):
        runs = []
        ok = json.dumps({"response": "Siap", "conversation_id": "c1", "usage": {"input_tokens": 5, "output_tokens": 5}})
        self.stub("_ordered_agy_profiles_for_model", lambda model: ["default"])
        self.stub("_agy_profile_quota_wait", lambda pid, model: 0)
        self.stub("_agy_profile_env", lambda pid: {})
        saved_run = server.subprocess.run
        server.subprocess.run = lambda cmd, **kw: runs.append(cmd) or _Proc(ok)
        try:
            agy_model = next(iter(server.MODEL_DISPLAY_TO_AGY_ID))
            server.call_verified_agy_cli(agy_model, staff("10:00"), [], "Cek", live_mcp_ctx=live(3, "03:09"))
        finally:
            server.subprocess.run = saved_run
        payload = next(a for a in runs[0] if a.startswith("-p="))
        gate = server.token_saver_gate("agy_cli", staff("10:00"), [], "Cek", live_mcp_ctx=live(3, "03:09"))
        self.assertIn(gate["static"], payload)
        self.assertLess(payload.index(gate["static"]), payload.index("DATA LIVE TERBARU"))


if __name__ == "__main__":
    unittest.main()
