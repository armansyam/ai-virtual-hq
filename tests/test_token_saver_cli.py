"""Uji jalur Claude Code CLI: flag ramping, prompt staf di --system-prompt, thinking mati, batas langganan, sesi per pekerjaan,
dan pencatatan cache write. CLI dipalsukan lewat subprocess.run, tanpa jaringan.
Jalankan: python3 -m unittest discover -s tests"""
import json
import os
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("APP_DATA_DIR", tempfile.mkdtemp(prefix="hq-test-"))
import server  # noqa: E402


class _Proc:
    def __init__(self, stdout, returncode=0, stderr=""):
        self.stdout, self.returncode, self.stderr = stdout, returncode, stderr


def _ok_json(text="Siap", sid="sess-1", usage=None):
    return json.dumps({"type": "result", "is_error": False, "result": text, "session_id": sid,
                       "usage": usage or {"input_tokens": 10, "cache_read_input_tokens": 900, "cache_creation_input_tokens": 300, "output_tokens": 40}})


class ClaudeCliTokenSaver(unittest.TestCase):
    def setUp(self):
        self.saved = {}
        self.runs = []
        self.replies = []
        self.stub("find_claude_cli_bin", lambda: "/usr/local/bin/claude")
        self.stub("detect_claude_local_session", lambda force=False: {"logged_in": True})
        self.stub("build_dynamic_mcp_context", lambda *a, **k: "")
        self.stub("load_token_saver_config", lambda: {"cliSessionReuse": True, "compressLlmOutput": True, "promptCaching": True})
        self.stub("_save_persisted_cli_sessions", lambda: None)
        self.recorded = []
        self.stub("record_token_usage", lambda *a, **k: self.recorded.append(k))
        self.saved["run"] = server.subprocess.run
        server.subprocess.run = self.fake_run
        server._CLAUDE_CLI_SESSIONS.clear()
        server._CLAUDE_LIMIT.update({"until": 0.0, "msg": ""})

    def tearDown(self):
        server.subprocess.run = self.saved.pop("run")
        for name, fn in self.saved.items():
            setattr(server, name, fn)
        server._CLAUDE_CLI_SESSIONS.clear()
        server._CLAUDE_LIMIT.update({"until": 0.0, "msg": ""})

    def stub(self, name, fn):
        self.saved.setdefault(name, getattr(server, name))
        setattr(server, name, fn)

    def fake_run(self, cmd, **kw):
        self.runs.append({"cmd": cmd, "env": kw.get("env") or {}})
        return self.replies.pop(0)

    def call(self, key="loop:x"):
        return server.call_local_claude_cli("Claude Haiku (Local Session)", "PROMPT STAF RAKA", [], "Tolong cek", session_key=key)

    def test_lean_flags_system_prompt_and_no_thinking(self):
        self.replies = [_Proc(_ok_json())]
        reply, engine = self.call()
        self.assertEqual(reply, "Siap")
        cmd = self.runs[0]["cmd"]
        for flag in ("--strict-mcp-config", "--disable-slash-commands", "--system-prompt"):
            self.assertIn(flag, cmd)
        self.assertIn("PROMPT STAF RAKA", cmd[cmd.index("--system-prompt") + 1])
        self.assertNotIn("PROMPT STAF RAKA", cmd[cmd.index("-p") + 1])
        self.assertEqual(self.runs[0]["env"].get("MAX_THINKING_TOKENS"), "0")
        self.assertEqual(self.recorded[0]["cache_write_tokens"], 300)

    def test_resume_keeps_system_prompt_and_sends_only_delta(self):
        self.replies = [_Proc(_ok_json(sid="s1")), _Proc(_ok_json(sid="s1"))]
        self.call()
        self.call()
        cmd = self.runs[1]["cmd"]
        self.assertIn("--resume", cmd)
        self.assertIn("PROMPT STAF RAKA", cmd[cmd.index("--system-prompt") + 1])
        self.assertTrue(cmd[cmd.index("-p") + 1].startswith("PESAN TERBARU DARI CEO"))

    def test_sessions_from_before_lean_mode_are_not_resumed(self):
        server._CLAUDE_CLI_SESSIONS["loop:x"] = {"id": "old", "model": "haiku", "ts": time.time(), "turns": 1}
        self.replies = [_Proc(_ok_json())]
        self.call()
        self.assertNotIn("--resume", self.runs[0]["cmd"])

    def test_session_limit_pauses_claude_until_reset(self):
        limit = json.dumps({"type": "result", "is_error": True, "result": "You've hit your session limit · resets 5:30am (Asia/Makassar)", "session_id": "s"})
        self.replies = [_Proc(limit, returncode=1)]
        with self.assertRaises(RuntimeError) as ctx:
            self.call()
        self.assertIn("habis", str(ctx.exception))
        self.assertEqual(server.classify_llm_error_type(str(ctx.exception)), "QUOTA")
        self.assertGreater(server._CLAUDE_LIMIT["until"], time.time())
        with self.assertRaises(RuntimeError):
            self.call()
        self.assertEqual(len(self.runs), 1, "CLI tidak boleh dijalankan lagi sebelum jam reset")

    def test_error_result_is_never_returned_as_work(self):
        bad = json.dumps({"type": "result", "is_error": True, "result": "API Error: overloaded", "session_id": "s"})
        self.replies = [_Proc(bad)]
        with self.assertRaises(RuntimeError):
            self.call()

    def test_reply_mentioning_limit_is_not_treated_as_limit(self):
        self.replies = [_Proc(_ok_json(text="Catatan: user bilang 'you hit your session limit' kemarin."))]
        reply, _ = self.call()
        self.assertIn("session limit", reply)
        self.assertEqual(server._CLAUDE_LIMIT["until"], 0.0)


class LimitResetParsing(unittest.TestCase):
    def test_reset_time_in_named_zone(self):
        ts = server._claude_limit_reset_ts("hit your session limit · resets 5:30am (Asia/Makassar)")
        tz = server.ZoneInfo("Asia/Makassar")
        when = datetime.fromtimestamp(ts, tz)
        self.assertEqual((when.hour, when.minute), (5, 30))
        self.assertTrue(0 < ts - time.time() <= 86400)

    def test_pm_and_unreadable_reset(self):
        when = datetime.fromtimestamp(server._claude_limit_reset_ts("resets 12:30am (Asia/Makassar)"), server.ZoneInfo("Asia/Makassar"))
        self.assertEqual((when.hour, when.minute), (0, 30))
        ts = server._claude_limit_reset_ts("hit your weekly limit · resets Dec 21")
        self.assertAlmostEqual(ts - time.time(), 3600, delta=5)


class CacheWriteAccounting(unittest.TestCase):
    def test_cost_charges_cache_write_above_input_rate(self):
        plain = server._estimate_model_cost_usd("claude-sonnet", 1_000_000, 0, 0)
        written = server._estimate_model_cost_usd("claude-sonnet", 1_000_000, 0, 0, cache_write_tokens=1_000_000)
        self.assertAlmostEqual(written, plain * 1.25, places=6)

    def test_usage_event_and_summary_carry_cache_write(self):
        server.reset_token_saver_stats()
        server.record_token_usage("Claude Haiku (Local Session)", "x", input_tokens=1000, cached_tokens=600, cache_write_tokens=300, output_tokens=50)
        st = server.load_token_saver_stats()
        self.assertEqual(st["cacheWriteTokens"], 300)
        self.assertEqual(st["recentCalls"][0]["cacheWriteTokens"], 300)
        self.assertEqual(server.get_usage_analytics("today")["summary"]["cacheWriteTokens"], 300)


class ToolLoopSessionScope(unittest.TestCase):
    def test_each_loop_gets_its_own_session_and_cleans_it_up(self):
        keys = []
        saved = {n: getattr(server, n) for n in ("run_agent_llm_unified", "update_world_state")}

        def fake(*a, **k):
            keys.append(k["session_key"])
            server._CLAUDE_CLI_SESSIONS[k["session_key"]] = {"id": "s", "model": "haiku", "ts": time.time(), "turns": 1, "lean": True}
            return "Laporan final.", "FAKE"

        server.run_agent_llm_unified = fake
        server.update_world_state = lambda *a, **k: None
        try:
            server.run_agent_with_tool_loop("m", "", "", "sys", [], "tugas 1", room="SOCIAL", agent_id=2, agent_name="Cleo")
            server.run_agent_with_tool_loop("m", "", "", "sys", [], "tugas 2", room="SOCIAL", agent_id=2, agent_name="Cleo")
        finally:
            for n, fn in saved.items():
                setattr(server, n, fn)
        self.assertEqual(len(set(keys)), 2)
        self.assertTrue(all(k.startswith("loop:SOCIAL:agent:2:") for k in keys))
        self.assertFalse(any(k in server._CLAUDE_CLI_SESSIONS for k in keys))


if __name__ == "__main__":
    unittest.main()
