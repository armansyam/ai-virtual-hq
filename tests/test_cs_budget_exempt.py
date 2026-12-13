"""Balasan email/DM pelanggan tetap jalan saat batas token harian habis; pekerjaan tim lain tetap dijeda."""
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
if not os.environ.get("APP_DATA_DIR"):
    os.environ["APP_DATA_DIR"] = tempfile.mkdtemp(prefix="hq-test-csbudget-")
import server  # noqa: E402


class CustomerRepliesDuringBudgetPause(unittest.TestCase):
    def setUp(self):
        self.board = [
            {"id": "task_email_1", "title": "Balas email: Halo", "dept": "ADMIN", "taskType": "email_cs", "status": "TODO"},
            {"id": "task_dm_1", "title": "Balas DM Instagram", "dept": "ADMIN", "taskType": "dm_cs", "status": "IN_PROGRESS"},
            {"id": "task_x", "title": "Riset kompetitor", "dept": "GROWTH", "taskType": "meeting_action_item", "status": "TODO"},
        ]
        self.started = []
        self.old = {k: getattr(server, k) for k in ("load_taskboard", "save_taskboard", "_execute_meeting_tasks_background")}
        server.load_taskboard = lambda: self.board
        server.save_taskboard = lambda tb: None
        server._execute_meeting_tasks_background = lambda tasks: self.started.extend(t["id"] for t in tasks)

    def tearDown(self):
        for k, v in self.old.items():
            setattr(server, k, v)

    def test_only_customer_reply_tasks_start(self):
        server.run_customer_replies_during_budget_pause()
        self.assertEqual(sorted(self.started), ["task_dm_1", "task_email_1"])
        other = next(t for t in self.board if t["id"] == "task_x")
        self.assertEqual(other["status"], "TODO")

    def test_nothing_starts_without_customer_tasks(self):
        self.board = [t for t in self.board if t["id"] == "task_x"]
        server.run_customer_replies_during_budget_pause()
        self.assertEqual(self.started, [])

    def test_normal_resume_still_runs_everything(self):
        server.resume_in_progress_tasks()
        self.assertEqual(sorted(self.started), ["task_dm_1", "task_email_1", "task_x"])


if __name__ == "__main__":
    unittest.main()
