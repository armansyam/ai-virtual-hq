"""Galat internal handler tag (THEME_DRAFT/POST_PACKAGE) tidak boleh disalahkan ke JSON staf dan tidak memicu kirim-ulang."""
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
if not os.environ.get("APP_DATA_DIR"):
    os.environ["APP_DATA_DIR"] = tempfile.mkdtemp(prefix="hq-test-taghandler-")
import server  # noqa: E402


class RunTagHandler(unittest.TestCase):
    def test_broken_json_is_reported_as_json_error_and_handler_not_called(self):
        called = []
        spec, res = server._run_tag_handler("THEME_DRAFT", '{"slug": ', lambda s: called.append(s) or {"ok": True})
        self.assertIsNone(spec)
        self.assertFalse(res["ok"])
        self.assertFalse(res.get("internal"))
        self.assertIn("JSON THEME_DRAFT tidak valid", res["error"])
        self.assertEqual(called, [])

    def test_internal_valueerror_is_not_blamed_on_json(self):
        def boom(spec):
            a, b = [spec["slug"]]  # persis galat "not enough values to unpack" yang muncul di produksi
            return {"ok": True}

        spec, res = server._run_tag_handler("THEME_DRAFT", '{"slug": "x"}', boom)
        self.assertEqual(spec, {"slug": "x"})
        self.assertTrue(res["internal"])
        self.assertFalse(res["ok"])
        self.assertNotIn("tidak valid", res["error"])
        self.assertIn("not enough values to unpack", res["error"])
        self.assertIn("jangan kirim ulang", res["error"])

    def test_internal_error_is_logged_with_traceback(self):
        import contextlib
        import io

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            server._run_tag_handler("POST_PACKAGE", "{}", lambda s: int("bukan angka"))
        out = buf.getvalue()
        self.assertIn("[tag-handler] galat internal POST_PACKAGE", out)
        self.assertIn("Traceback", out)

    def test_success_passes_result_through(self):
        spec, res = server._run_tag_handler("POST_PACKAGE", '{"a": 1}', lambda s: {"ok": True, "dir": "d"})
        self.assertEqual((spec, res), ({"a": 1}, {"ok": True, "dir": "d"}))

    def test_handler_rejection_is_left_for_staff_to_fix(self):
        _, res = server._run_tag_handler("THEME_DRAFT", "{}", lambda s: {"ok": False, "error": "slug wajib"})
        self.assertEqual(res, {"ok": False, "error": "slug wajib"})
        self.assertFalse(res.get("internal"))

    def test_non_dict_handler_result_is_a_clean_error(self):
        _, res = server._run_tag_handler("THEME_DRAFT", "{}", lambda s: None)
        self.assertFalse(res["ok"])


if __name__ == "__main__":
    unittest.main()
