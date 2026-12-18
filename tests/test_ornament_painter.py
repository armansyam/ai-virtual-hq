import os
import shutil
import sys
import os
import json
import tempfile
import time
import unittest

import server


@unittest.skipUnless(shutil.which("bwrap") or shutil.which("sandbox-exec"), "butuh sandbox OS")
class OrnamentPainterTest(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.mkdtemp()
        self.assets = os.path.join(self.work, "assets")
        os.makedirs(self.assets)

    def tearDown(self):
        shutil.rmtree(self.work, ignore_errors=True)

    def _script(self, name, body):
        with open(os.path.join(self.assets, name), "w", encoding="utf-8") as f:
            f.write(body)

    def test_pillow_script_paints_referenced_png(self):
        self._script("siger.py", "import sys\nfrom PIL import Image, ImageDraw\nim = Image.new('RGBA', (64, 64))\n"
                                 "ImageDraw.Draw(im).ellipse((8, 8, 56, 56), fill=(200, 160, 60, 255))\nim.save(sys.argv[1])\n")
        issues = server._rasterize_theme_assets(self.work, '<div style="background:url(assets/siger.png)"></div>')
        self.assertEqual(issues, [])
        from PIL import Image
        self.assertEqual(Image.open(os.path.join(self.assets, "siger.png")).size, (64, 64))

    def test_script_has_no_network(self):
        self._script("curi.py", "import sys, socket\nsocket.create_connection(('1.1.1.1', 80), timeout=5)\nopen(sys.argv[1], 'wb').write(b'x')\n")
        issues = server._rasterize_theme_assets(self.work, "url(assets/curi.png)")
        self.assertEqual(len(issues), 1)
        self.assertFalse(os.path.isfile(os.path.join(self.assets, "curi.png")))

    def test_script_cannot_write_outside_work(self):
        target = os.path.join(tempfile.gettempdir(), "ornamen-bocor-test.txt")
        if os.path.exists(target):
            os.remove(target)
        self._script("bocor.py", f"import sys\nopen({target!r}, 'w').write('x')\nopen(sys.argv[1], 'wb').write(b'x')\n")
        server._rasterize_theme_assets(self.work, "url(assets/bocor.png)")
        self.assertFalse(os.path.exists(target))

    def test_render_photos_shared_with_writer(self):
        sheet = os.path.join(self.work, "m.png")
        open(sheet, "wb").write(b"png")
        server._share_render_with_writer(self.work, {"mobile": sheet, "catalog": sheet})
        self.assertEqual(sorted(os.listdir(os.path.join(self.work, "foto"))), ["sheet-mobile.png"])


class ThemePublishTest(unittest.TestCase):
    def test_slots_come_from_tokens_in_master(self):
        html = "<img src='{{landingCoverUrl}}'><div style='{{closingBgStyle}}'></div><img src='{{mainPhotoUrl}}'>"
        self.assertEqual(server.theme_media_slots(html, "EVENT"),
                         {"LANDING_COVER": {"places": ["Sampul"]}, "CLOSING_COVER": {"places": ["Penutup"]}, "EVENT_PHOTO": {"places": ["Profil"]}})
        self.assertEqual(server.theme_media_slots("<p>tanpa foto</p>", "WEDDING"), {})

    def _publish(self, verdict, mcp_ok=True):
        calls = []
        orig = (server._vision_judge, server.call_remote_mcp_tool)
        server._vision_judge = lambda *a, **k: verdict
        server.call_remote_mcp_tool = lambda name, args, **k: (calls.append((name, args)) or {"ok": mcp_ok, "error": "x"})
        try:
            meta = {"name": "Uji", "eventType": "WEDDING", "style": "traditional", "concept": "c"}
            out = server.publish_reviewed_theme("uji-tema", meta, "{{homePhotoUrl}}", {"mobile": "/tmp/m.png"})
        finally:
            server._vision_judge, server.call_remote_mcp_tool = orig
        return out, calls

    def test_dimas_pass_lets_bima_publish(self):
        (ok, note), calls = self._publish('{"hp":true,"adat":true,"foto":true,"beda":true,"issues":[]}')
        self.assertTrue(ok)
        self.assertEqual(calls, [("luxvite_set_theme_active", {"themeId": "uji-tema", "active": True, "reviewedBy": "Dimas",
                                                               "mediaSlots": {"HOME_PHOTO": {"places": ["Seksi pembuka"]}}})])

    def test_any_failed_check_keeps_draft(self):
        (ok, note), calls = self._publish('{"hp":true,"adat":false,"foto":true,"beda":true,"issues":["siger dipakai sebagai pola"]}')
        self.assertFalse(ok)
        self.assertEqual(calls, [])
        self.assertIn("adat", note)


class ThemeWeekProgressTest(unittest.TestCase):
    def test_counts_published_this_week_and_attempts_today(self):
        today = time.strftime("%Y-%m-%d %H:%M:%S")
        stamp = time.strftime("%Y%m%d-%H%M%S")
        q = [{"id": "theme_1", "dept": "THEMES", "status": "DIPAKAI", "createdAt": today},
             {"id": "theme_2", "dept": "THEMES", "status": "SIAP_DIPAKAI", "createdAt": today},
             {"id": "laporan_3", "dept": "THEMES", "status": "DIPAKAI", "createdAt": today},
             {"id": "theme_4", "dept": "THEMES", "status": "DIPAKAI", "createdAt": "2020-01-01 10:00:00"}]
        with tempfile.TemporaryDirectory() as d:
            for n in (f"{stamp}-tema-a", f"{stamp}-tema-b", f"{stamp}-tema-ditolak", "20200101-100000-tema-lama", f"{stamp[:6]}{int(stamp[6:8]) % 28 + 1:02d}-000000-tema-hari-lain", f"{stamp}-laporan-x"):
                os.makedirs(os.path.join(d, n))
            orig = (server.load_content_queue, server.CONTENT_QUEUE_DIR)
            server.load_content_queue, server.CONTENT_QUEUE_DIR = (lambda: q), d
            try:
                self.assertEqual(server.theme_week_progress(), (1, 3))
            finally:
                server.load_content_queue, server.CONTENT_QUEUE_DIR = orig


class WriterFallbackTest(unittest.TestCase):
    def test_claude_failure_falls_back_to_api_model(self):
        names = ("_resolve_agent_model_creds", "_atelier_claude_cli_run", "_resolve_fallback_model_for_agent",
                 "_resolve_model_creds_by_id", "_atelier_api_run")
        orig = {n: getattr(server, n) for n in names}
        calls = []
        def boom(*a, **k):
            raise RuntimeError("usage limit")
        server._resolve_agent_model_creds = lambda aid: ("Claude Opus (Local Session)", "", "")
        server._atelier_claude_cli_run = boom
        server._resolve_fallback_model_for_agent = lambda aid, mid: "agnes/agnes-2.5-flash"
        server._resolve_model_creds_by_id = lambda mid: ("http://router/v1", "k")
        server._atelier_api_run = lambda *a: calls.append(a[1]) or ("ok", "API")
        try:
            self.assertEqual(server._atelier_writer_turn("m", "/tmp", "WEDDING", {}), ("ok", "API"))
            self.assertEqual(calls, ["agnes/agnes-2.5-flash"])
        finally:
            for n, f in orig.items():
                setattr(server, n, f)


class UnseenBlockerTest(unittest.TestCase):
    def test_unverified_blockers_do_not_block(self):
        real, unseen = server._split_unseen_blockers([
            "BELUM TERVERIFIKASI (bukti tangkapan layar kurang): isi slide Kisah",
            "Kisah: BELUM TERBUKTI LULUS (bukan cacat yang terlihat, tetapi bukti kurang)",
            "screenshot tidak memuat isi beberapa seksi",
            "Sampul HP: selotip menimpa teks undangan",
        ])
        self.assertEqual(real, ["Sampul HP: selotip menimpa teks undangan"])
        self.assertEqual(len(unseen), 3)


class StuckTechnicalTest(unittest.TestCase):
    def test_stops_after_same_technical_issue_three_times(self):
        t = lambda iss: {"verdict": "TEKNIS", "issues": iss}
        same = ["Token engine hilang: landingCoverUrl"]
        self.assertFalse(server._atelier_stuck_on_same_technical([t(same), t(same)]))
        self.assertTrue(server._atelier_stuck_on_same_technical([t(["x"]), t(same), t(same), t(same)]))
        self.assertFalse(server._atelier_stuck_on_same_technical([t(same), t(["lain"]), t(same)]))
        self.assertFalse(server._atelier_stuck_on_same_technical([t(same), t(same), {"verdict": "REVISE", "issues": same}]))


class DailyCapTest(unittest.TestCase):
    def test_theme_draft_refused_when_daily_cap_reached(self):
        orig = (server.theme_week_progress, server.tools_readiness, server._active_theme_list)
        server.theme_week_progress = lambda now_ts=None: (0, server.THEME_DAILY_MAX_ATTEMPTS)
        server.tools_readiness = lambda: []
        server._active_theme_list = lambda: []
        spec = {"slug": "uji-cap", "name": "Uji", "style": "modern", "eventType": "WEDDING", "concept": "k" * 220,
                "sections": {k: "x" * 50 for k in server.THEME_BRIEF_SECTIONS}}
        try:
            res = server.create_theme_draft_from_spec(spec)
            self.assertFalse(res["ok"])
            self.assertTrue(res.get("internal"))
            self.assertIn("batas", res["error"])
        finally:
            server.theme_week_progress, server.tools_readiness, server._active_theme_list = orig


class PublishSeesSheetsTest(unittest.TestCase):
    def test_dimas_gets_sheets_that_still_exist_after_workdir_cleanup(self):
        import tempfile
        data = tempfile.mkdtemp(prefix="hq-uji-terbit-")
        seen = {}

        def fake_check(work, event_type, base=""):
            shots = os.path.join(work, "shots")
            os.makedirs(shots, exist_ok=True)
            p = os.path.join(shots, "sheet-mobile.png")
            open(p, "wb").write(b"png")
            return {"ok": True, "issues": [], "sheets": {"mobile": p}, "html": "<html>{{landingCoverUrl}}</html>"}

        def fake_publish(slug, meta, html, sheets, research="", publish=True):
            seen["exists"] = all(os.path.isfile(p) for p in sheets.values())
            return False, "uji"

        patches = {
            "DATA_DIR": data, "theme_week_progress": lambda now_ts=None: (0, 0), "tools_readiness": lambda: [],
            "_active_theme_list": lambda: [], "latest_theme_research": lambda: ("", 0),
            "_prepare_atelier_workdir": lambda work, spec, et, research: [], "_atelier_writer_prompt": lambda spec, et: "tulis",
            "_load_atelier_checkpoint": lambda slug, work: None, "_atelier_writer_turn": lambda m, w, et, st: ("ok", "uji"),
            "_atelier_check": fake_check, "_share_render_with_writer": lambda w, s: None,
            "critique_theme_draft": lambda *a, **k: {"round": 1, "score": 8, "verdict": "PASS", "strengths": [], "issues": [], "fixes": []},
            "call_remote_mcp_tool": lambda *a, **k: {"ok": True}, "publish_reviewed_theme": fake_publish,
            "update_world_state": lambda *a, **k: None, "bump_world_chat_version": lambda *a, **k: None,
            "load_content_queue": lambda: [], "save_content_queue": lambda q: None,
        }
        orig = {k: getattr(server, k) for k in patches}
        for k, v in patches.items():
            setattr(server, k, v)
        spec = {"slug": "uji-terbit", "name": "Uji", "style": "modern", "eventType": "WEDDING", "concept": "k" * 220,
                "sections": {k: "x" * 50 for k in server.THEME_BRIEF_SECTIONS}}
        try:
            server.create_theme_draft_from_spec(spec)
        finally:
            for k, v in orig.items():
                setattr(server, k, v)
        self.assertTrue(seen.get("exists"), "foto untuk Dimas harus masih ada setelah folder kerja dihapus")


class VisionImageShrinkTest(unittest.TestCase):
    def test_big_png_is_sent_as_small_jpeg_and_small_files_untouched(self):
        import random
        from PIL import Image
        d = tempfile.mkdtemp(prefix="hq-uji-vision-")
        big = os.path.join(d, "sheet-mobile.png")
        rnd = random.Random(1)
        im = Image.new("RGB", (2400, 1800))
        im.putdata([(rnd.randrange(256), rnd.randrange(256), rnd.randrange(256)) for _ in range(2400 * 1800)])
        im.save(big)
        mime, data = server._vision_image_bytes(big)
        self.assertEqual(mime, "image/jpeg")
        self.assertLess(len(data), os.path.getsize(big) // 3)
        small = os.path.join(d, "kecil.png")
        Image.new("RGB", (40, 40), (200, 10, 10)).save(small)
        mime, data = server._vision_image_bytes(small)
        self.assertEqual(mime, "image/png")
        self.assertEqual(data, open(small, "rb").read())
        shutil.rmtree(d, ignore_errors=True)


class CoverFitTest(unittest.TestCase):
    def test_cover_fit_results_become_issues(self):
        fit = [{"viewport": "390x660", "found": True, "issues": ["sampul bisa di-scroll"]},
               {"viewport": "430x932", "found": True, "issues": []},
               {"viewport": "1366x768", "found": False}]
        out = server._cover_fit_issues(fit, ['cover-names "Raditya & Alana" 56px'])
        self.assertEqual(len(out), 2)
        self.assertIn("390x660", out[0])
        self.assertIn("angka mati", out[1])
        self.assertEqual(server._cover_fit_issues([{"viewport": "360x640", "issues": []}]), [])

    def test_name_fit_required(self):
        self.assertTrue(server._name_fit_issues(".cover-names{font-size:clamp(3.5rem,15vw,4rem)}"))
        self.assertEqual(server._name_fit_issues(".n{font-size:calc(clamp(1.7rem,11vw,3.6rem) * var(--lux-name-fit, 1))}"), [])

    def test_display_text_guide_extracts_section_4b(self):
        import tempfile
        root = tempfile.mkdtemp(prefix="hq-uji-panduan-")
        os.makedirs(os.path.join(root, "docs"))
        with open(os.path.join(root, server.THEME_GUIDE_DOC), "w", encoding="utf-8") as f:
            f.write("## 4. Lain\nx\n\n## 4B. Teks Tampilan di Ponsel\nPakai --lux-name-fit.\n\n---\n\n## 5. Registrasi\ny\n")
        orig = server._theme_project_path
        server._theme_project_path = lambda: root
        try:
            g = server._display_text_guide()
        finally:
            server._theme_project_path = orig
            shutil.rmtree(root, ignore_errors=True)
        self.assertIn("--lux-name-fit", g)
        self.assertNotIn("Registrasi", g)

    def test_recipe_has_must_keep_section(self):
        r = server._atelier_recipe("WEDDING")
        self.assertIn("## F. Boleh beda, wajib sama", r)
        self.assertIn("100svh", r)


class ImageGenerationTest(unittest.TestCase):
    def _png(self, color=(255, 255, 255), dot=(200, 150, 20)):
        import io
        from PIL import Image, ImageDraw
        im = Image.new("RGB", (64, 64), color)
        ImageDraw.Draw(im).ellipse([20, 20, 44, 44], fill=dot)
        b = io.BytesIO()
        im.save(b, "PNG")
        return b.getvalue()

    def test_reads_b64_and_chat_image_answers(self):
        import base64
        png = self._png()
        b64 = base64.b64encode(png).decode()
        self.assertEqual(server._image_bytes_from_response(json.dumps({"data": [{"b64_json": b64}]}), "", ""), png)
        chat = {"choices": [{"message": {"images": [{"image_url": {"url": "data:image/png;base64," + b64}}]}}]}
        self.assertEqual(server._image_bytes_from_response(json.dumps(chat), "", ""), png)
        with self.assertRaises(RuntimeError):
            server._image_bytes_from_response(json.dumps({"choices": [{"message": {"content": "maaf"}}]}), "", "")

    def test_cutout_makes_plain_background_transparent_and_crops(self):
        import io
        from PIL import Image
        im = Image.open(io.BytesIO(server.image_cutout(self._png())))
        self.assertEqual(im.mode, "RGBA")
        self.assertLess(im.size[0], 64)
        self.assertEqual(im.getpixel((im.size[0] // 2, im.size[1] // 2))[3], 255)

    def test_ornament_request_file_is_fulfilled_and_capped(self):
        assets = tempfile.mkdtemp()
        with open(os.path.join(assets, "suntiang.gambar.txt"), "w") as f:
            f.write("mahkota suntiang emas berlapis")
        orig = server.image_generate
        server.image_generate = lambda prompt, **k: (self._png(), "gemini/uji-image")
        try:
            self.assertEqual(server._generate_ornament(assets, "suntiang", "suntiang.png"), "")
            self.assertTrue(os.path.isfile(os.path.join(assets, "suntiang.png")))
            with open(os.path.join(assets, server._ORNAMENT_COUNT_FILE), "w") as f:
                f.write(str(server.IMAGE_RUN_MAX))
            self.assertIn("Batas", server._generate_ornament(assets, "suntiang", "lain.png"))
        finally:
            server.image_generate = orig

    def test_writer_prompt_mentions_image_tool_only_when_available(self):
        on = server._atelier_writer_prompt({"name": "S", "style": "traditional", "_image_tool": True}, "WEDDING")
        off = server._atelier_writer_prompt({"name": "S", "style": "traditional"}, "WEDDING")
        self.assertIn(server.ORNAMENT_REQUEST_EXT, on)
        self.assertNotIn(server.ORNAMENT_REQUEST_EXT, off)

    def test_settings_reject_models_9router_does_not_list(self):
        orig = server.image_models
        server.image_models = lambda force=False: [{"id": "gemini/gemini-2.5-flash-image", "kind": "model"}]
        try:
            res = server.image_settings_save({"order": ["router:tidak-ada"]})
        finally:
            server.image_models = orig
        self.assertFalse(res["ok"])


class BaseThemeModeTest(unittest.TestCase):
    def test_gaps_already_missing_in_base_are_not_writer_errors(self):
        base = '<p data-lux-field="guestName">{{firstName}} {{landingCoverUrl}}</p>'
        issues = ["Token engine hilang: landingCoverUrl, showStory, homePhotoUrl.",
                  "Label Studio (data-lux-field) hilang: guestName, customLabels.x.",
                  "Warna mati di luar :root (#fff); pakai var(--...) atau color-mix."]
        out = server._drop_base_gaps(issues, base)
        self.assertEqual(out[0], "Token engine hilang: landingCoverUrl.")
        self.assertEqual(out[1], "Label Studio (data-lux-field) hilang: guestName.")
        self.assertIn("Warna mati", out[2])
        colors = server._drop_base_gaps(["Warna mati di luar :root (#ffffff, #c0ffee, 5x rgb/hsl); pakai var(--...) atau color-mix."],
                                        "<style>.a{color:#ffffff;background:rgba(0,0,0,.1)}</style>")
        self.assertEqual(colors, ["Warna mati baru di luar :root (#c0ffee, 4x rgb/hsl baru); pakai var(--...) atau color-mix."])
        self.assertEqual(server._drop_base_gaps(issues, ""), issues)

    def test_pick_base_prefers_brief_then_same_style(self):
        orig = (dict(server.THEME_BASE_CANDIDATES), server._theme_master_file)
        server.THEME_BASE_CANDIDATES["WEDDING"] = {"traditional": ["toraja", "gowa"], "modern": ["chronicle"], "minimalist": []}
        server._theme_master_file = lambda tid, et: (f"/x/{tid}.html" if tid != "hablur" or et == "WEDDING" else "")
        try:
            self.assertEqual(server._pick_theme_base({"base": "gowa", "style": "modern"}, "WEDDING"), "gowa")
            self.assertEqual(server._pick_theme_base({"base": "tidak-ada", "style": "modern"}, "WEDDING"), "hablur")
            self.assertEqual(server._pick_theme_base({"style": "traditional"}, "WEDDING"), "hablur")  # bawaan: paling lengkap
            self.assertEqual(server._pick_theme_base({"style": "modern"}, "EVENT"), "")
        finally:
            server.THEME_BASE_CANDIDATES.clear()
            server.THEME_BASE_CANDIDATES.update(orig[0])
            server._theme_master_file = orig[1]

    def test_base_writer_prompt_edits_copy(self):
        p = server._atelier_writer_prompt({"name": "Suntiang", "style": "traditional", "base": "toraja"}, "WEDDING")
        self.assertIn("salinan tema Luxvite 'toraja'", p)
        self.assertIn("Edit", p)

    def test_publish_waits_for_ceo(self):
        orig = server.dimas_review_theme
        server.dimas_review_theme = lambda *a, **k: {"pass": True, "checks": {}, "issues": []}
        try:
            ok, note = server.publish_reviewed_theme("uji", {"eventType": "WEDDING"}, "{{homePhotoUrl}}", {}, publish=False)
        finally:
            server.dimas_review_theme = orig
        self.assertFalse(ok)
        self.assertIn(server.THEME_WAIT_CEO_NOTE, note)


class PhotoSlotAutofixTest(unittest.TestCase):
    BP = ("<html><head><style>/* {x} */ .cover-overlay { background: url('{{landingCoverUrl}}') center/cover; }\n"
          "@media (min-width: 1024px) { .desktop-hero { background: url('{{sidebarPhotoUrl}}'); } .cover-overlay { background-image: url('{{landingCoverDesktopUrl}}'); } }\n"
          ".x{color:var(--primary)}</style></head><body></body></html>")

    def test_restores_rules_for_elements_present(self):
        master = '<html><head><style>.cover-overlay{background:var(--bg-dark)}</style></head><body><div class="cover-overlay big"></div></body></html>'
        html, fixed = server._autofix_photo_slots(master, self.BP)
        self.assertEqual(fixed, ["landingCoverUrl", "landingCoverDesktopUrl"])
        self.assertIn("{{landingCoverUrl}}", html)
        self.assertIn("@media (min-width: 1024px) { .cover-overlay", html)
        self.assertNotIn("{{sidebarPhotoUrl}}", html)   # .desktop-hero tidak ada di master: tidak dipasang

    def test_no_change_when_tokens_present(self):
        master = "<style>.a{background:url('{{landingCoverUrl}}')}.b{background:url('{{landingCoverDesktopUrl}}')}.c{background:url('{{sidebarPhotoUrl}}')}</style>"
        self.assertEqual(server._autofix_photo_slots(master, self.BP), (master, []))


class RecipeTest(unittest.TestCase):
    def test_recipe_includes_blueprint_traits(self):
        d = tempfile.mkdtemp()
        orig = server.THEME_REF_DIR
        server.THEME_REF_DIR = d
        row = "|".join(["DIV", "block", "row", "center", "static", "none", "1", "-", "0", "0", "0", "16", "normal", "none", "0", "horizontal-tb", "0", "0.9"])
        with open(os.path.join(d, "blueprint-wedding-1.json"), "w") as f:
            json.dump({"fingerprint": {"story": [row] * 5}}, f)
        os.makedirs(os.path.join(d, "blueprint-wedding-1"))
        with open(os.path.join(d, "blueprint-wedding-1", "preview.html"), "w") as f:
            f.write('<section id="story"><div class="journey-timeline story-chapter-block"></div></section>')
        try:
            recipe = server._atelier_recipe("WEDDING")
            self.assertIn("Resep tema Luxvite", recipe)
            self.assertIn("**#story**: rata center (5/5 elemen), 1 kolom", recipe)
            self.assertIn("journey-timeline", recipe)
        finally:
            server.THEME_REF_DIR = orig


class LeanRevisionTest(unittest.TestCase):
    def test_revision_message_is_self_contained_and_edit_only(self):
        msg = server._atelier_revision_message({"name": "Sage & Cream", "style": "modern"}, "WEDDING", "Kritik: X")
        self.assertIn("Sage & Cream", msg)
        self.assertIn("jangan memakai Write pada master.html", msg)
        self.assertIn("Kritik: X", msg)

    def test_claude_cli_never_resumes_old_session(self):
        names = ("find_claude_cli_bin", "detect_claude_local_session")
        orig = {n: getattr(server, n) for n in names}
        orig_run = server.subprocess.run
        seen = []
        class P:
            returncode, stdout, stderr = 0, '{"result":"ok","session_id":"s1"}', ""
        server.find_claude_cli_bin = lambda: "/bin/claude"
        server.detect_claude_local_session = lambda force=False: {"logged_in": True}
        server.subprocess.run = lambda cmd, **k: seen.append(cmd) or P()
        try:
            state = {}
            server._atelier_claude_cli_run("Claude Opus (Local Session)", "m1", "/tmp", state)
            server._atelier_claude_cli_run("Claude Opus (Local Session)", "m2", "/tmp", state)
            self.assertTrue(all("--resume" not in c for c in seen))
        finally:
            server.subprocess.run = orig_run
            for n, f in orig.items():
                setattr(server, n, f)


if __name__ == "__main__":
    unittest.main()
