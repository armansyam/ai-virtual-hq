"""Uji koneksi Media Sosial (Meta) dan alat lihat visual — tanpa jaringan (HTTP dipalsukan)."""
import json
import os
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
if not os.environ.get("APP_DATA_DIR"):
    os.environ["APP_DATA_DIR"] = tempfile.mkdtemp(prefix="hq-test-social-")
import hq_social  # noqa: E402
import server  # noqa: E402


class _Patch:
    def __init__(self, obj=None, **kw):
        self.obj, self.kw, self.old = obj or server, kw, {}

    def __enter__(self):
        for k, v in self.kw.items():
            self.old[k] = getattr(self.obj, k)
            setattr(self.obj, k, v)
        return self

    def __exit__(self, *a):
        for k, v in self.old.items():
            setattr(self.obj, k, v)


class FakeHttp:
    def __init__(self, routes):
        self.routes = routes  # list of (method, substring, response or callable or Exception)
        self.calls = []

    def __call__(self, method, url, params=None):
        self.calls.append((method, url, dict(params or {})))
        for m, sub, resp in self.routes:
            if m == method and sub in url:
                if isinstance(resp, Exception):
                    raise resp
                if callable(resp):
                    return resp(url, params or {})
                return resp
        raise AssertionError(f"rute tidak terduga: {method} {url}")


def _cfg(**meta):
    base = {"appId": "A1", "appSecret": "abcd1234", "pageId": "P1", "pageName": "Luxvite.id", "pageToken": "PT9876",
            "igUserId": "IG1", "igUsername": "luxvite.id", "threadsUserId": "TH1", "threadsToken": "THT5555"}
    base.update(meta)
    return {"meta": base, "mediaPublicBaseUrl": "https://media.luxvite.id/", "dailyLimit": 3, "firstPostApproved": {},
            "postLog": [], "hashtagLog": [], "competitors": []}


ITEM = {"id": "q1", "status": "SIAP_POSTING", "qa": "PASS", "format": "carousel", "caption": "Halo",
        "slides": ["content-queue/x/slide-01.png", "content-queue/x/slide-02.png", "content-queue/x/slide-03.png"]}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        hq_social.init(self.tmp)
        self._old_http = hq_social.http_json
        self._old_sleep = hq_social._sleep

    def tearDown(self):
        hq_social.http_json = self._old_http
        hq_social._sleep = self._old_sleep

    def use(self, routes):
        fake = FakeHttp(routes)
        hq_social.http_json = fake
        return fake


class ConfigStore(Base):
    def test_mask_hides_secrets(self):
        m = hq_social.mask_config(_cfg())
        self.assertEqual(m["meta"]["appSecret"], "••••1234")
        dumped = json.dumps(m)
        for raw in ("abcd1234", "PT9876", "THT5555"):
            self.assertNotIn(raw, dumped)
        self.assertTrue(m["platforms"]["instagram"]["connected"])
        self.assertEqual(m["platforms"]["instagram"]["account"], "@luxvite.id")

    def test_merge_keeps_secret_when_masked(self):
        out = hq_social.merge_settings(_cfg(), {"meta": {"appSecret": "••••1234"}, "dailyLimit": 5})
        self.assertEqual(out["meta"]["appSecret"], "abcd1234")
        self.assertEqual(out["dailyLimit"], 5)

    def test_competitors_normalized(self):
        out = hq_social.normalize_competitors("@kompetitor_a, kompetitorB\n https://instagram.com/kompetitor_c/")
        self.assertEqual(out, ["kompetitor_a", "kompetitorb", "kompetitor_c"])

    def test_save_load_roundtrip(self):
        hq_social.save_config(_cfg())
        self.assertEqual(hq_social.load_config()["meta"]["pageId"], "P1")


class MetaClient(Base):
    def test_connect_stores_page_and_ig(self):
        self.use([("GET", "/oauth/access_token", {"access_token": "LL", "expires_in": 5184000}),
                  ("GET", "/me/accounts", {"data": [{"id": "P1", "name": "Luxvite.id", "access_token": "PT",
                                                      "instagram_business_account": {"id": "IG1", "username": "luxvite.id"}}]})])
        res = hq_social.meta_connect("A1", "S1", "short")
        self.assertTrue(res["ok"], res)
        cfg = hq_social.load_config()
        self.assertEqual(cfg["meta"]["igUserId"], "IG1")
        self.assertEqual(cfg["meta"]["pageToken"], "PT")

    def test_connect_finds_page_from_token_grants_when_accounts_is_empty(self):
        """Facebook Login for Business bisa memberi akses ke Page tetapi me/accounts tetap kosong."""
        fake = self.use([("GET", "/oauth/access_token", {"access_token": "LL", "expires_in": 5184000}),
                         ("GET", "/me/accounts", {"data": []}),
                         ("GET", "/debug_token", {"data": {"granular_scopes": [
                             {"scope": "pages_show_list", "target_ids": ["P9"]},
                             {"scope": "instagram_basic", "target_ids": ["IG9"]}]}}),
                         ("GET", "/P9", {"id": "P9", "name": "Luxvite.id", "access_token": "PT9",
                                         "instagram_business_account": {"id": "IG9", "username": "luxvite.id"}})])
        res = hq_social.meta_connect("A1", "S1", "short")
        self.assertTrue(res["ok"], res)
        m = hq_social.load_config()["meta"]
        self.assertEqual((m["pageId"], m["pageToken"], m["igUserId"]), ("P9", "PT9", "IG9"))
        debug = next(c for c in fake.calls if c[1].endswith("/debug_token"))
        self.assertEqual(debug[2]["access_token"], "A1|S1")

    def test_connect_reports_when_token_grants_no_page(self):
        hq_social.save_config(_cfg())
        self.use([("GET", "/oauth/access_token", {"access_token": "LL"}),
                  ("GET", "/me/accounts", {"data": []}),
                  ("GET", "/debug_token", {"data": {"granular_scopes": []}})])
        res = hq_social.meta_connect("A1", "S1", "short")
        self.assertFalse(res["ok"])
        self.assertIn("pages_show_list", res["error"])
        self.assertEqual(hq_social.load_config()["meta"]["pageToken"], "PT9876")  # sambungan lama tidak ditimpa

    def test_reconnecting_clears_the_blocked_mark(self):
        """Tanda terblokir dari token lama tidak boleh menyembunyikan akun yang baru disambung ulang."""
        hq_social.save_config(_cfg())
        for p in ("instagram", "facebook", "threads"):
            hq_social.mark_platform_health(p, False, "Token kedaluwarsa")
        self.use([("GET", "/oauth/access_token", {"access_token": "LL"}),
                  ("GET", "/me/accounts", {"data": [{"id": "P1", "name": "Luxvite.id", "access_token": "PT",
                                                      "instagram_business_account": {"id": "IG1", "username": "luxvite.id"}}]})])
        self.assertTrue(hq_social.meta_connect("A1", "S1", "short")["ok"])
        cfg = hq_social.load_config()
        self.assertFalse(hq_social.platform_blocked(cfg, "instagram"))
        self.assertFalse(hq_social.platform_blocked(cfg, "facebook"))
        self.assertTrue(hq_social.platform_blocked(cfg, "threads"))  # Threads punya token sendiri
        self.use([("GET", "threads.net/v1.0/access_token", {"access_token": "THLL", "expires_in": 5184000}),
                  ("GET", "threads.net/v1.0/me", {"id": "TH1", "username": "luxvite.id"})])
        self.assertTrue(hq_social.threads_connect("TS1", "THshort")["ok"])
        self.assertFalse(hq_social.platform_blocked(hq_social.load_config(), "threads"))

    def test_threads_connect_exchanges_short_token_with_threads_secret(self):
        hq_social.save_config(_cfg(threadsToken="", threadsUserId=""))
        fake = self.use([("GET", "threads.net/v1.0/access_token", {"access_token": "THLL", "expires_in": 5184000}),
                         ("GET", "threads.net/v1.0/me", {"id": "TH1", "username": "luxvite.id"})])
        res = hq_social.threads_connect("TS1", "THshort")
        self.assertTrue(res["ok"], res)
        exchange = next(c for c in fake.calls if c[1].endswith("/access_token"))
        self.assertEqual(exchange[2]["client_secret"], "TS1")  # rahasia aplikasi Threads, bukan rahasia app Meta
        m = hq_social.load_config()["meta"]
        self.assertEqual((m["threadsToken"], m["threadsUserId"], m["threadsUsername"]), ("THLL", "TH1", "luxvite.id"))
        self.assertEqual(m["threadsAppSecret"], "TS1")
        self.assertEqual(m["appSecret"], "abcd1234")
        self.assertEqual(m["pageToken"], "PT9876")  # sambungan Instagram/Facebook tidak tersentuh

    def test_threads_connect_accepts_long_lived_token_via_refresh(self):
        hq_social.save_config(_cfg(threadsToken="", threadsUserId=""))
        self.use([("GET", "threads.net/v1.0/access_token", hq_social.GraphError("Session key invalid", code=190)),
                  ("GET", "threads.net/v1.0/refresh_access_token", {"access_token": "THLL2", "expires_in": 5000000}),
                  ("GET", "threads.net/v1.0/me", {"id": "TH1", "username": "luxvite.id"})])
        res = hq_social.threads_connect("TS1", "THlong")
        self.assertTrue(res["ok"], res)
        m = hq_social.load_config()["meta"]
        self.assertEqual(m["threadsToken"], "THLL2")
        self.assertAlmostEqual(m["threadsTokenExpiresAt"], time.time() + 5000000, delta=60)

    def test_threads_connect_refuses_unexchanged_short_token(self):
        # Rahasia salah atau token pendek yang tidak bisa ditukar: jangan disimpan seolah berlaku 60 hari.
        hq_social.save_config(_cfg(threadsToken="", threadsUserId=""))
        self.use([("GET", "threads.net/v1.0/access_token", hq_social.GraphError("Error validating client secret", code=101)),
                  ("GET", "threads.net/v1.0/refresh_access_token", hq_social.GraphError("token too young", code=190)),
                  ("GET", "threads.net/v1.0/me", {"id": "TH1", "username": "luxvite.id"})])
        res = hq_social.threads_connect("WRONG", "THshort")
        self.assertFalse(res["ok"])
        self.assertIn("Threads App Secret", res["error"])
        self.assertEqual(hq_social.load_config()["meta"]["threadsToken"], "")

    def test_threads_connect_rejects_invalid_token(self):
        hq_social.save_config(_cfg(threadsToken="", threadsUserId=""))
        self.use([("GET", "threads.net/v1.0/access_token", hq_social.GraphError("bad", code=190)),
                  ("GET", "threads.net/v1.0/refresh_access_token", hq_social.GraphError("bad", code=190)),
                  ("GET", "threads.net/v1.0/me", hq_social.GraphError("Invalid OAuth access token", code=190))])
        res = hq_social.threads_connect("TS1", "THbad")
        self.assertFalse(res["ok"])
        self.assertIn("Threads", res["error"])
        self.assertEqual(hq_social.load_config()["meta"]["threadsToken"], "")

    def test_mask_hides_threads_app_secret(self):
        self.assertTrue(hq_social.mask_config(_cfg(threadsAppSecret="tsecret99"))["meta"]["threadsAppSecret"].startswith(hq_social.MASK))

    def test_publish_refused_without_media_base(self):
        fake = self.use([])
        cfg = _cfg()
        cfg["mediaPublicBaseUrl"] = ""
        ok, msg = hq_social.can_publish(cfg, "instagram", ITEM)
        self.assertFalse(ok)
        self.assertIn("URL publik media", msg)
        self.assertEqual(fake.calls, [])

    def test_publish_refused_without_qa_pass(self):
        ok, msg = hq_social.can_publish(_cfg(), "instagram", dict(ITEM, qa="REVISI"))
        self.assertFalse(ok)
        self.assertIn("Senna", msg)

    def test_daily_limit(self):
        cfg = _cfg()
        for i in range(3):
            hq_social.record_post(cfg, "instagram", {"ok": True, "id": f"m{i}", "permalink": "p"})
        ok, msg = hq_social.can_publish(cfg, "instagram", ITEM)
        self.assertFalse(ok)
        self.assertIn("batas", msg)

    def test_ig_carousel_flow(self):
        hq_social.save_config(_cfg())
        n = {"c": 0}

        def child(url, p):
            n["c"] += 1
            return {"id": f"c{n['c']}"}
        fake = self.use([("POST", "/IG1/media_publish", {"id": "M1"}),
                         ("POST", "/IG1/media", lambda u, p: {"id": "PARENT"} if p.get("media_type") == "CAROUSEL" else child(u, p)),
                         ("GET", "/M1", {"permalink": "https://instagram.com/p/abc"})])
        res = hq_social.publish(ITEM, "instagram", "https://media.luxvite.id/")
        self.assertEqual(res["permalink"], "https://instagram.com/p/abc")
        kids = [c for c in fake.calls if c[0] == "POST" and c[2].get("is_carousel_item") == "true"]
        self.assertEqual(len(kids), 3)
        self.assertEqual(kids[0][2]["image_url"], "https://media.luxvite.id/content-queue/x/slide-01.png")
        parent = next(c for c in fake.calls if c[2].get("media_type") == "CAROUSEL")
        self.assertEqual(parent[2]["children"], "c1,c2,c3")

    def test_reel_polls_until_finished(self):
        hq_social.save_config(_cfg())
        hq_social._sleep = lambda s: None
        states = iter([{"status_code": "IN_PROGRESS"}, {"status_code": "FINISHED"}])
        fake = self.use([("POST", "/IG1/media_publish", {"id": "M2"}),
                         ("POST", "/IG1/media", {"id": "R1"}),
                         ("GET", "/R1", lambda u, p: next(states)),
                         ("GET", "/M2", {"permalink": "https://instagram.com/reel/x"})])
        res = hq_social.publish({"format": "reel", "video": "content-queue/r/reel.mp4", "caption": "x"}, "instagram", "https://m/")
        self.assertTrue(res["ok"])
        self.assertTrue(any(c[0] == "POST" and "media_publish" in c[1] for c in fake.calls))

    def test_threads_text_image(self):
        hq_social.save_config(_cfg())
        fake = self.use([("POST", "/TH1/threads_publish", {"id": "T9"}),
                         ("POST", "/TH1/threads", {"id": "TC"}),
                         ("GET", "/T9", {"permalink": "https://threads.net/t/9"})])
        res = hq_social.publish({"format": "feed", "slides": ["content-queue/a/slide-01.png"], "caption": "x"}, "threads", "https://m/")
        self.assertTrue(res["ok"])
        self.assertEqual(fake.calls[0][2]["media_type"], "IMAGE")

    def test_graph_error_readable(self):
        hq_social.save_config(_cfg())
        self.use([("GET", "", hq_social.GraphError("Error validating access token", code=190))])
        out = hq_social.meta_test()
        self.assertIn("sambung ulang", out["instagram"]["error"])

    def test_hashtag_quota(self):
        cfg = _cfg()
        cfg["hashtagLog"] = [{"tag": f"tag{i}", "ts": time.time()} for i in range(30)]
        hq_social.save_config(cfg)
        self.use([("GET", "/ig_hashtag_search", {"data": [{"id": "H1"}]}), ("GET", "/H1/", {"data": []})])
        with self.assertRaises(hq_social.GraphError) as cm:
            hq_social.ig_hashtag("baru")
        self.assertIn("30 hashtag", str(cm.exception))
        self.assertEqual(hq_social.ig_hashtag("tag3"), [])

    def test_engagement_rate(self):
        self.assertEqual(hq_social.engagement_rate({"like_count": 10, "comments_count": 2, "saved": 3, "shares": 1, "reach": 200}, 500), 0.08)
        self.assertEqual(hq_social.engagement_rate({"like_count": 10, "comments_count": 0}, 100), 0.1)


class _Vis(_Patch):
    """Palsukan jalur vision 9router: reply = teks atau fungsi(model, system_prompt, user_text, images) -> teks/Exception."""

    def __init__(self, reply, models=("gc/gemini-3-flash-preview", "gh/gpt-4.1"), agy=None, claude=None):
        self.calls = []

        def post(ep, key, model, system_prompt, user_text, images, max_tokens):
            self.calls.append({"model": model, "system": system_prompt, "user": user_text, "images": list(images)})
            out = reply(model, system_prompt, user_text, images) if callable(reply) else reply
            if isinstance(out, Exception):
                raise out
            return out
        server.VISION_LAST.update(model="", at=0.0, purpose="")
        server._VISION_COOLDOWN.clear()
        server._VISION_PRIMARY_DOWN["until"] = 0.0
        def cli(fn):
            def run(*a, **k):
                out = fn() if callable(fn) else fn
                if isinstance(out, Exception):
                    raise out
                return out
            return run
        super().__init__(_vision_post=post, _vision_router=lambda: ("http://router", "k"), vision_models=lambda force=False: list(models),
                         _vision_agy=cli(agy), _vision_claude_cli=cli(claude))


def _jpeg(path):
    from PIL import Image
    Image.new("RGB", (900, 1200), (200, 170, 120)).save(path, "JPEG")
    return path


class ViewTool(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.p = _Patch(ensure_obsidian_vault_seeded=lambda force_sync=False: self.tmp, _resolve_host=lambda h: ["93.184.216.34"])
        self.p.__enter__()

    def tearDown(self):
        self.p.__exit__()

    def test_blocks_private_and_non_http(self):
        with _Patch(_resolve_host=lambda h: {"127.0.0.1": ["127.0.0.1"], "192.168.100.83": ["192.168.100.83"],
                                              "169.254.169.254": ["169.254.169.254"]}.get(h, ["93.184.216.34"])):
            for bad in ("file:///etc/passwd", "http://127.0.0.1/", "http://192.168.100.83/x", "http://169.254.169.254/", "ftp://a.com/x"):
                self.assertFalse(server.view_url_allowed(bad)[0], bad)
            self.assertTrue(server.view_url_allowed("https://example.com/a.jpg")[0])

    def test_view_sends_attachments_and_saves_reference(self):
        img = _jpeg(os.path.join(self.tmp, "shot.jpg"))
        vis = _Vis("CATATAN VISUAL:\nPalet krem-emas, ornamen songket, tipografi serif besar.")
        with _Patch(view_capture=lambda url, out_dir: [img]), vis:
            ok, msg = server.view_visual(["https://contoh-undangan.id/demo"], 5, "THEMES", "Bima")
        self.assertTrue(ok, msg)
        self.assertEqual(vis.calls[0]["images"], [img])
        self.assertEqual(vis.calls[0]["model"], "gc/gemini-3-flash-preview")
        self.assertIn("songket", msg)
        ref = os.path.join(self.tmp, "riset", "referensi")
        files = os.listdir(ref)
        self.assertEqual(sum(f.endswith(".jpg") for f in files), 1)
        md = next(f for f in files if f.endswith(".md"))
        self.assertIn("https://contoh-undangan.id/demo", open(os.path.join(ref, md), encoding="utf-8").read())

    def test_view_reports_blind_model(self):
        img = _jpeg(os.path.join(self.tmp, "shot.jpg"))
        with _Patch(view_capture=lambda url, out_dir: [img]), _Vis("Maaf, saya tidak dapat melihat gambar."):
            ok, msg = server.view_visual(["https://contoh.id/x"], 5, "THEMES", "Bima")
        self.assertFalse(ok)
        self.assertIn("tidak bisa melihat gambar", msg)
        self.assertFalse(os.path.isdir(os.path.join(self.tmp, "riset", "referensi")) and
                         any(f.endswith(".md") for f in os.listdir(os.path.join(self.tmp, "riset", "referensi"))))

    def test_view_blind_in_other_language(self):
        img = _jpeg(os.path.join(self.tmp, "shot.jpg"))
        for reply in ("Tôi không thể nhìn hình ảnh đó – bạn chưa đính kèm.", "Palet bagus sekali, menurut saya mewah."):
            with _Patch(view_capture=lambda url, out_dir: [img]), _Vis(reply):
                ok, msg = server.view_visual(["https://contoh.id/x"], 5, "THEMES", "Bima")
            self.assertFalse(ok, reply)

    def test_view_limit(self):
        img = _jpeg(os.path.join(self.tmp, "shot.jpg"))
        caps = []
        with _Patch(view_capture=lambda url, out_dir: (caps.append(url) or [img])), _Vis("CATATAN VISUAL: cukup panjang di sini."):
            server.view_visual([f"https://contoh.id/{i}" for i in range(8)], 5, "THEMES", "Bima")
        self.assertEqual(len(caps), 6)


class ToolResultsNotCut(unittest.TestCase):
    def test_staff_receive_the_whole_theme_catalog(self):
        """Katalog 46 tema ~16 ribu huruf; dulu dipotong ke 2.000 sehingga staf melaporkan data tidak tersedia."""
        themes = [{"id": f"tema-{i}", "name": f"Tema nomor {i}", "status": "ACTIVE", "mode": "WEDDING", "note": "x" * 150} for i in range(60)]
        prompts = []

        def llm(model, ep, key, system, history, prompt, **kw):
            prompts.append(prompt)
            return ('[[TOOL_CALL:{"source":"remote_mcp","tool":"luxvite_list_themes_catalog","args":{}}]]' if len(prompts) == 1 else "selesai"), "stub"

        with _Patch(run_agent_llm_unified=llm, call_remote_mcp_tool=lambda *a, **k: {"ok": True, "result": {"themes": themes}},
                    update_world_state=lambda *a, **k: None):
            server.run_agent_with_tool_loop("m", "", "", "sys", [], "cek katalog", room="THEMES", max_steps=2)
        self.assertIn("tema-59", prompts[-1])


class SocialToolLoop(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        hq_social.init(self.tmp)
        cfg = _cfg()
        hq_social.save_config(cfg)
        self.queue = [dict(ITEM)]
        self.apv = []
        self.published = []
        self.p = _Patch(load_content_queue=lambda: self.queue, save_content_queue=lambda q: None,
                        _queue_agent_action_for_ceo_approval=lambda *a, **k: (self.apv.append((a, k)) or "appr_1"),
                        bump_world_chat_version=lambda *a, **k: None, social_media_base=lambda: "https://hq.luxvite.id/")
        self.p.__enter__()
        self.hp = _Patch(hq_social, publish=lambda item, platform, base: (self.published.append(platform) or
                                                                           {"ok": True, "id": "M1", "permalink": "https://instagram.com/p/x"}))
        self.hp.__enter__()

    def tearDown(self):
        self.hp.__exit__()
        self.p.__exit__()

    def test_publish_first_post_goes_to_manager(self):
        ok, msg = server.social_tool("publish", {"queueId": "q1", "platform": "instagram"}, 17, "Senna", "SOCIAL")
        self.assertTrue(ok, msg)
        self.assertIn("menunggu persetujuan kepala departemen", msg)
        self.assertEqual(self.apv[0][0][0], "SOCIAL_PUBLISH")
        self.assertEqual(self.published, [])

    def test_publish_after_first_runs_and_marks_posted(self):
        cfg = hq_social.load_config()
        cfg["firstPostApproved"] = {"instagram": True}
        hq_social.save_config(cfg)
        ok, msg = server.social_tool("publish", {"queueId": "q1", "platform": "instagram"}, 17, "Senna", "SOCIAL")
        self.assertTrue(ok, msg)
        self.assertEqual(self.published, ["instagram"])
        self.assertEqual(self.queue[0]["status"], "POSTED")
        self.assertEqual(self.queue[0]["permalink"], "https://instagram.com/p/x")

    def test_approved_action_executes_publish(self):
        with _Patch(REPORTS_DIR=self.tmp, BASE_DIR=self.tmp):
            os.makedirs(os.path.join(self.tmp, "reports"), exist_ok=True)
            res = server._execute_approved_agent_action({"kind": "SOCIAL_PUBLISH", "title": "x", "payload": {"queueId": "q1", "platform": "instagram"}})
        self.assertTrue(res.get("ok"), res)
        self.assertEqual(self.published, ["instagram"])
        self.assertTrue(hq_social.load_config()["firstPostApproved"]["instagram"])

    def test_tool_loop_dispatches_view(self):
        calls = []
        script = ['[[TOOL_CALL:{"source":"view","urls":["https://example.com/a.jpg"]}]]', "selesai"]
        n = {"i": 0}

        def fake(*a, **k):
            n["i"] += 1
            return script[min(n["i"] - 1, 1)], "FAKE"
        ex = []
        with _Patch(run_agent_llm_unified=fake, view_visual=lambda urls, aid, room, name, purpose="", demo=False: (calls.append(urls) or (True, "catatan"))):
            server.run_agent_with_tool_loop("m", "", "", "s", [], "lihat", executed_tools=ex, room="THEMES", agent_id=5, agent_name="Bima")
        self.assertEqual(calls, [["https://example.com/a.jpg"]])
        self.assertTrue(any(t["source"] == "VIEW" for t in ex))

    def test_catalog_lists_social_tools_per_dept(self):
        fin, _ = server.build_dynamic_mcp_context_with_trace("halo", room="FINANCE", agent_id=29)
        soc, _ = server.build_dynamic_mcp_context_with_trace("halo", room="SOCIAL", agent_id=17)
        thm, _ = server.build_dynamic_mcp_context_with_trace("halo", room="THEMES", agent_id=5)
        self.assertNotIn('"action":"publish"', fin)
        for k in ('"action":"publish"', '"action":"competitor"', '"source":"view"'):
            self.assertIn(k, soc)
        self.assertIn('"source":"view"', thm)
        self.assertIn('"action":"competitor"', thm)
        self.assertNotIn('"action":"publish"', thm)

    def test_critique_visual_uses_api_when_cli_quota(self):
        sheet = _jpeg(os.path.join(self.tmp, "sheet.jpg"))
        vis = _Vis('{"score":8,"blocking":[],"fixes":["rapikan slide 2"]}')
        with _Patch(_agy_quota_wait=lambda m: 3600), vis:
            res = server.critique_visual("feed", sheet, "brief")
        self.assertEqual(res["score"], 8)
        self.assertTrue(vis.calls[0]["images"] and all(os.path.basename(p).endswith(".jpg") for p in vis.calls[0]["images"]))


class SocialEndpoints(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        hq_social.init(self.tmp)
        hq_social.save_config(_cfg())

    def test_every_staff_sees_live_social_status(self):
        # GM di Townhall / meja pribadi juga harus tahu akun sudah tersambung, bukan menjawab dari catatan lama.
        for room, aid in (("TOWNHALL", 10), ("FINANCE", 29), ("", 10)):
            ctx, _ = server.build_dynamic_mcp_context_with_trace("apakah sudah bisa akses instagram?", room=room, agent_id=aid)
            self.assertIn("STATUS MEDIA SOSIAL", ctx, room)
            self.assertIn("Instagram @luxvite.id: tersambung", ctx)
            self.assertIn("Facebook Page Luxvite.id: tersambung", ctx)
            self.assertIn("Threads: tersambung", ctx)
            for raw in ("abcd1234", "PT9876", "THT5555"):
                self.assertNotIn(raw, ctx)

    def test_live_social_status_when_disconnected(self):
        hq_social.save_config({"meta": {}})
        ctx, _ = server.build_dynamic_mcp_context_with_trace("halo", room="TOWNHALL", agent_id=10)
        self.assertIn("Instagram: belum tersambung", ctx)

    def test_status_never_leaks_tokens(self):
        out = json.dumps(server.social_status_payload())
        for raw in ("abcd1234", "PT9876", "THT5555"):
            self.assertNotIn(raw, out)

    def test_settings_roundtrip_masked(self):
        masked = server.social_status_payload()["social"]
        masked["dailyLimit"] = 5
        res = server.social_settings_save(masked)
        self.assertTrue(res["ok"])
        cfg = hq_social.load_config()
        self.assertEqual(cfg["meta"]["appSecret"], "abcd1234")
        self.assertEqual(cfg["meta"]["pageToken"], "PT9876")
        self.assertEqual(cfg["dailyLimit"], 5)

    def test_meta_save_reuses_stored_secret_when_masked(self):
        seen = {}
        with _Patch(hq_social, meta_connect=lambda a, s, u, t="": (seen.update(a=a, s=s, u=u) or {"ok": True, "message": "ok"})):
            res = server.social_meta_save({"appId": "A1", "appSecret": "••••1234", "userToken": "EAAnew"})
        self.assertTrue(res["ok"])
        self.assertEqual(seen["s"], "abcd1234")

    def test_meta_save_without_token_stores_credentials_for_login_button(self):
        """Tombol Login FB memakai App ID + Secret tersimpan, jadi keduanya harus bisa disimpan tanpa token."""
        cfg = hq_social.load_config()
        cfg["meta"]["oauthConfigId"] = "CFG-LAMA"
        hq_social.save_config(cfg)
        res = server.social_meta_save({"appId": "A2", "appSecret": "rahasia-baru", "userToken": ""})
        self.assertTrue(res["ok"])
        self.assertTrue(res["needsLogin"])
        m = hq_social.load_config()["meta"]
        self.assertEqual((m["appId"], m["appSecret"]), ("A2", "rahasia-baru"))
        self.assertNotIn("oauthConfigId", m)  # konfigurasi login milik app lama tidak berlaku di app baru

    def test_meta_save_same_app_keeps_login_config(self):
        cfg = hq_social.load_config()
        cfg["meta"].update({"appId": "A1", "oauthConfigId": "CFG1"})
        hq_social.save_config(cfg)
        res = server.social_meta_save({"appId": "A1", "appSecret": "rahasia-baru", "userToken": ""})
        self.assertTrue(res["ok"])
        self.assertEqual(hq_social.load_config()["meta"]["oauthConfigId"], "CFG1")

    def test_meta_save_new_app_needs_new_secret(self):
        cfg = hq_social.load_config()
        cfg["meta"]["appId"] = "A1"
        hq_social.save_config(cfg)
        res = server.social_meta_save({"appId": "A2", "appSecret": "••••1234", "userToken": ""})
        self.assertFalse(res["ok"])
        self.assertEqual(hq_social.load_config()["meta"]["appId"], "A1")

    def test_meta_save_threads_only_keeps_facebook(self):
        seen = {}
        with _Patch(hq_social, meta_connect=lambda *a, **k: self.fail("token Facebook tidak boleh diminta ulang"),
                    threads_connect=lambda s, t: (seen.update(s=s, t=t) or {"ok": True, "message": "Threads tersambung."})):
            res = server.social_meta_save({"appId": "A1", "appSecret": "••••1234", "userToken": "", "threadsAppSecret": "TS1",
                                           "threadsToken": "THshort"})
        self.assertTrue(res["ok"], res)
        self.assertEqual(seen, {"s": "TS1", "t": "THshort"})

    def test_meta_save_threads_reuses_stored_threads_secret(self):
        cfg = hq_social.load_config()
        cfg["meta"]["threadsAppSecret"] = "TSstored"
        hq_social.save_config(cfg)
        seen = {}
        with _Patch(hq_social, threads_connect=lambda s, t: (seen.update(s=s) or {"ok": True, "message": "ok"})):
            server.social_meta_save({"threadsAppSecret": "••••ored", "threadsToken": "THshort"})
        self.assertEqual(seen["s"], "TSstored")

    def test_meta_save_rejects_threads_token_in_facebook_field(self):
        with _Patch(hq_social, meta_connect=lambda *a: self.fail("token Threads tidak boleh dikirim ke Facebook")):
            res = server.social_meta_save({"appId": "A1", "appSecret": "••••1234", "userToken": "THAAxyz123"})
        self.assertFalse(res["ok"])
        self.assertIn("token Threads", res["error"])

    def test_meta_save_rejects_facebook_token_in_threads_field(self):
        with _Patch(hq_social, threads_connect=lambda *a: self.fail("token Facebook tidak boleh dikirim ke Threads")):
            res = server.social_meta_save({"threadsAppSecret": "TS1", "threadsToken": "EAAxyz123"})
        self.assertFalse(res["ok"])
        self.assertIn("token Facebook", res["error"])

    def test_meta_save_threads_section_without_token_says_so(self):
        res = server.social_meta_save({"threadsAppSecret": "TS1", "threadsToken": ""})
        self.assertFalse(res["ok"])
        self.assertIn("Token Threads", res["error"])

    def test_ui_has_separate_threads_section(self):
        html = open(os.path.join(ROOT, "index.html"), encoding="utf-8").read()
        for k in ("saveMetaConnection('meta')", "saveMetaConnection('threads')", 'id="social-threads-msg"', "Rahasia aplikasi Threads"):
            self.assertIn(k, html)

    def test_meta_save_threads_requires_threads_secret(self):
        with _Patch(hq_social, threads_connect=lambda *a: self.fail("tanpa Threads App Secret tidak boleh menyambung")):
            res = server.social_meta_save({"threadsToken": "THshort"})
        self.assertFalse(res["ok"])
        self.assertIn("Threads App Secret", res["error"])

    def test_ui_has_social_card(self):
        html = open(os.path.join(ROOT, "index.html"), encoding="utf-8").read()
        for k in ('id="social-settings-card"', "saveMetaConnection(", "testSocial(", "saveSocialSettings(", "Segera", "Lihat postingan",
                  "riset/KOMPETITOR", 'id="social-watchlist"', 'id="social-media-status"'):
            self.assertIn(k, html)
        for gone in ('id="social-competitors"', 'id="social-media-base"'):
            self.assertNotIn(gone, html)
        panel = html[html.index('id="settings-panel-SOCIAL"'):html.index('id="settings-panel-MCP"')]
        self.assertIn('id="social-settings-card"', panel)
        api = html[html.index('id="settings-panel-API"'):html.index('id="settings-panel-SOCIAL"')]
        self.assertNotIn('id="social-settings-card"', api)


def _utc_for_local_hour(day, hour):
    import datetime as _dt
    local = _dt.datetime(2026, 12, day, hour, 0).astimezone()
    return local.astimezone(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+0000")


class DailyPull(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        hq_social.init(self.tmp)
        hq_social.save_config(_cfg())
        os.makedirs(os.path.join(self.tmp, "vault"), exist_ok=True)
        self.note = os.path.join(self.tmp, "vault", "DEPT-SOCIAL.md")
        with open(self.note, "w", encoding="utf-8") as f:
            f.write("---\nupdated: x\n---\n# Social\n")
        posts = []
        for i, (lk, fmt, hr) in enumerate([(50, "CAROUSEL_ALBUM", 19), (40, "CAROUSEL_ALBUM", 19), (30, "VIDEO", 12),
                                           (20, "IMAGE", 9), (2, "IMAGE", 8), (1, "IMAGE", 7)]):
            posts.append({"id": f"p{i}", "caption": f"post {i}", "media_type": fmt, "timestamp": _utc_for_local_hour(i + 1, hr),
                          "permalink": f"https://instagram.com/p/{i}", "like_count": lk, "comments_count": 0, "reach": 100})
        self.p = _Patch(ensure_obsidian_vault_seeded=lambda force_sync=False: os.path.join(self.tmp, "vault"))
        self.p.__enter__()
        self.h = _Patch(hq_social, ig_insights=lambda limit=25: posts, ig_profile=lambda: {"followers_count": 100},
                        ig_competitor=lambda u: {"username": u, "followers_count": 900, "media": []})
        self.h.__enter__()

    def tearDown(self):
        self.h.__exit__()
        self.p.__exit__()

    def _read(self):
        with open(self.note, encoding="utf-8") as f:
            return f.read()

    def test_pull_writes_top_and_bottom_posts(self):
        res = server.run_social_daily_pull()
        self.assertTrue(res["ok"], res)
        md = self._read()
        self.assertIn("## 📈 Performa & Kompetitor", md)
        self.assertIn("50.0%", md)
        self.assertIn("1.0%", md)
        self.assertIn("CAROUSEL", md)
        self.assertIn("19:00", md)

    def test_pull_skips_when_not_connected(self):
        hq_social.save_config({**_cfg(), "meta": {}})
        before = self._read()
        res = server.run_social_daily_pull()
        self.assertEqual(res, {"ok": False, "skipped": "belum tersambung"})
        self.assertEqual(self._read(), before)

    def test_pull_once_per_day(self):
        server.run_social_daily_pull()
        self.assertTrue(server.run_social_daily_pull().get("skipped"))


class CompetitorWatchlist(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        hq_social.init(self.tmp)
        hq_social.save_config({**_cfg(), "meta": {}})
        self.vault = os.path.join(self.tmp, "vault")
        os.makedirs(self.vault)
        with open(os.path.join(self.vault, "00-INDEX.md"), "w", encoding="utf-8") as f:
            f.write("# Index\n\n## 🗺️ Jaringan Memori Departemen\n- **[[DEPT-SOCIAL]]** — Social\n\n## ⚡ Keputusan\n- x\n")
        self.tb = []
        self.started = []
        self.p = _Patch(ensure_obsidian_vault_seeded=lambda force_sync=False: self.vault, load_taskboard=lambda: list(self.tb),
                        save_taskboard=lambda tasks: self.tb.__init__(tasks), bump_world_chat_version=lambda *a, **k: None,
                        _execute_meeting_tasks_background=lambda tasks: self.started.extend(tasks))
        self.p.__enter__()

    def tearDown(self):
        self.p.__exit__()

    def test_watch_writes_vault_note_and_index_link_once(self):
        self.assertTrue(server.competitor_watch("@Kompetitor_A", "undangan premium adat", "Bima")[0])
        self.assertTrue(server.competitor_watch("https://instagram.com/kompetitor.b/", "harga murah", "Bima")[0])
        self.assertCountEqual(server.competitor_watchlist(), ["kompetitor_a", "kompetitor.b"])
        note = open(os.path.join(self.vault, "riset", "KOMPETITOR.md"), encoding="utf-8").read()
        self.assertIn("undangan premium adat", note)
        self.assertIn("Bima", note)
        idx = open(os.path.join(self.vault, "00-INDEX.md"), encoding="utf-8").read()
        self.assertEqual(idx.count("[[riset/KOMPETITOR]]"), 1)

    def test_watch_duplicate_and_unwatch(self):
        server.competitor_watch("kompetitor_a", "x", "Bima")
        self.assertFalse(server.competitor_watch("kompetitor_a", "x", "Bima")[0])
        self.assertTrue(server.competitor_watch("kompetitor_a", "", "Bima", remove=True)[0])
        self.assertEqual(server.competitor_watchlist(), [])

    def test_watch_verifies_account_when_connected(self):
        hq_social.save_config(_cfg())

        def bad(u):
            raise hq_social.GraphError("not found", code=110)
        with _Patch(hq_social, ig_competitor=bad):
            ok, msg = server.competitor_watch("tidak_ada", "x", "Bima")
        self.assertFalse(ok)
        self.assertEqual(server.competitor_watchlist(), [])

    def test_watch_via_tool(self):
        ok, msg = server.social_tool("watch", {"username": "kompetitor_c", "reason": "tema adat"}, 5, "Bima", "THEMES")
        self.assertTrue(ok, msg)
        self.assertEqual(server.competitor_watchlist(), ["kompetitor_c"])
        self.assertFalse(server.social_tool("watch", {"username": "x"}, 29, "Tika", "FINANCE")[0])

    def test_research_task_created_once_when_list_short(self):
        server.ensure_competitor_research_task()
        server.ensure_competitor_research_task()
        mine = [t for t in self.tb if str(t["id"]).startswith("task_kompetitor_")]
        self.assertEqual(len(mine), 1)
        self.assertEqual(mine[0]["dept"], "THEMES")
        self.assertIn("social", mine[0]["instruction"])
        self.assertEqual(len(self.started), 1)

    def test_draft_theme_review_task_created_once(self):
        sync = {"on_disk_but_not_yet_on_prod_api": ["pelangi", "sorak"]}
        server.ensure_draft_theme_review_task(sync)
        server.ensure_draft_theme_review_task(sync)
        mine = [t for t in self.tb if str(t["id"]).startswith("task_tema_draf_")]
        self.assertEqual(len(mine), 1)
        self.assertEqual(mine[0]["agentName"], "Bima")
        self.assertIn("pelangi, sorak", mine[0]["instruction"])
        self.assertIn("antrean persetujuan", mine[0]["instruction"])
        self.assertIsNone(server.ensure_draft_theme_review_task({"on_disk_but_not_yet_on_prod_api": []}))

    def test_no_task_when_list_full(self):
        for i in range(5):
            server.competitor_watch(f"komp_{i}", "x", "Bima")
        server.ensure_competitor_research_task()
        self.assertFalse(any(str(t["id"]).startswith("task_kompetitor_") for t in self.tb))


class CompetitorDemos(unittest.TestCase):
    """Demo tema publik kompetitor: dilihat tim, dicatat otomatis di vault riset/KOMPETITOR (bukan isian CEO)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        hq_social.init(self.tmp)
        hq_social.save_config({**_cfg(), "meta": {}})
        self.vault = os.path.join(self.tmp, "vault")
        os.makedirs(self.vault)
        with open(os.path.join(self.vault, "00-INDEX.md"), "w", encoding="utf-8") as f:
            f.write("# Index\n\n## 🗺️ Jaringan Memori Departemen\n- **[[DEPT-SOCIAL]]** — Social\n")
        self.img = _jpeg(os.path.join(self.tmp, "shot.jpg"))
        self.p = _Patch(ensure_obsidian_vault_seeded=lambda force_sync=False: self.vault, _resolve_host=lambda h: ["93.184.216.34"],
                        view_capture=lambda url, out_dir: [self.img])
        self.p.__enter__()
        self.vis = _Vis("CATATAN VISUAL:\nSampul gunungan emas, font serif.")
        self.vis.__enter__()

    def tearDown(self):
        self.vis.__exit__()
        self.p.__exit__()

    def test_demo_view_recorded_once_with_reference_link(self):
        for _ in range(2):
            ok, msg = server.view_visual(["https://kompetitor.id/demo/jawa-klasik?ref=1"], 5, "THEMES", "Bima", "sampul adat Jawa", demo=True)
            self.assertTrue(ok, msg)
        demos = server.competitor_demos()
        self.assertEqual(len(demos), 1)
        self.assertIn("sampul adat Jawa", demos[0][1])
        self.assertIn("[[riset/referensi/", demos[0][1])
        idx = open(os.path.join(self.vault, "00-INDEX.md"), encoding="utf-8").read()
        self.assertEqual(idx.count("[[riset/KOMPETITOR]]"), 1)

    def test_non_demo_view_not_recorded_and_sections_coexist(self):
        server.view_visual(["https://museum.id/siger.jpg"], 5, "THEMES", "Bima", "bentuk siger")
        self.assertEqual(server.competitor_demos(), [])
        server.view_visual(["https://kompetitor.id/demo/a"], 5, "THEMES", "Bima", "demo a", demo=True)
        self.assertTrue(server.competitor_watch("kompetitor_a", "tema adat", "Bima")[0])
        self.assertEqual(server.competitor_watchlist(), ["kompetitor_a"])
        self.assertEqual([u for u, _ in server.competitor_demos()], ["https://kompetitor.id/demo/a"])

    def test_known_demos_in_research_prompt(self):
        self.assertIn("masih kosong", server._known_demos_text())
        server.record_competitor_demo("https://kompetitor.id/demo/b", "palet hijau", "Bima")
        self.assertIn("https://kompetitor.id/demo/b", server._known_demos_text())


class ResearchVisualLoop(unittest.TestCase):
    """Riset tidak boleh selesai sebelum MELIHAT referensi dan demo kompetitor."""

    def _run(self, replies, **kw):
        prompts, view_args = [], []

        def fake_llm(mid, ep, key, sys_p, history, cur, **k):
            prompts.append(cur)
            return replies.pop(0), "F"

        def fake_view(urls, agent_id, room, agent_name, purpose="", demo=False):
            view_args.append((list(urls), demo))
            return True, f"### {urls[0]}\nPalet emas.\n(Tersimpan di papan referensi: riset/referensi/20261210-x.md)"
        with _Patch(run_agent_llm_unified=fake_llm, view_visual=fake_view, _resolve_agent_model_creds=lambda aid: ("m", "", ""),
                    update_world_state=lambda *a, **k: None):
            report, _ = server._research_with_tools(5, "Bima", "Riset.", min_fetched=0, **kw)
        return report, prompts, view_args

    def test_nudges_until_reference_and_demo_viewed(self):
        replies = ["Laporan", '[[TOOL_CALL:{"source":"view","urls":["https://museum.id/a.jpg"],"purpose":"busana"}]]', "Laporan",
                   '[[TOOL_CALL:{"source":"view","urls":["https://kompetitor.id/demo"],"purpose":"demo","demo":true}]]', "Laporan final"]
        report, prompts, views = self._run(replies, min_viewed=2, min_demo=1)
        self.assertIn("belum MELIHAT referensi visual", prompts[1])
        self.assertIn("belum MELIHAT demo tema kompetitor", prompts[3])
        self.assertEqual(views, [(["https://museum.id/a.jpg"], False), (["https://kompetitor.id/demo"], True)])
        self.assertTrue(report.startswith("Laporan final"))
        self.assertIn("## Referensi visual yang dilihat (ditulis HQ)", report)
        self.assertIn("[[riset/referensi/20261210-x]]", report)

    def test_nudges_until_reference_code_studied(self):
        import hq_web
        orig = hq_web.source
        got = []
        hq_web.source = lambda url, start=0, n=0: (got.append(url) or {"ok": True, "url": url, "code": "<section class=cover>", "stylesheets": []})
        try:
            replies = ["Laporan", '[[TOOL_CALL:{"source":"web","action":"source","url":"https://kompetitor.id/demo"}]]', "Laporan final"]
            report, prompts, _ = self._run(replies, min_source=1)
        finally:
            hq_web.source = orig
        self.assertIn("belum MEMBEDAH KODE", prompts[1])
        self.assertIn("<section class=cover>", prompts[2])
        self.assertEqual(got, ["https://kompetitor.id/demo"])
        self.assertIn("## Kode referensi yang dibedah (ditulis HQ)\n- https://kompetitor.id/demo", report)

    def test_source_trims_scripts_and_lists_stylesheets(self):
        import hq_web
        orig = hq_web.raw_page
        html = '<html><head><link rel="stylesheet" href="/a.css"><script>' + "x" * 900 + '</script></head><body><img src="data:image/png;base64,' + "A" * 200 + '"><section>Sampul</section></body></html>'
        hq_web.raw_page = lambda url: (True, html)
        try:
            res = hq_web.source("https://kompetitor.id/demo")
        finally:
            hq_web.raw_page = orig
        self.assertTrue(res["ok"])
        self.assertIn("<section>Sampul</section>", res["code"])
        self.assertIn("skrip dipendekkan", res["code"])
        self.assertNotIn("A" * 100, res["code"])
        self.assertEqual(res["stylesheets"], ["https://kompetitor.id/a.css"])

    def test_no_visual_requirement_by_default(self):
        report, prompts, views = self._run(["Laporan langsung"])
        self.assertEqual(report, "Laporan langsung")
        self.assertEqual(views, [])

    def test_view_calls_capped(self):
        tag = '[[TOOL_CALL:{"source":"view","urls":["https://a.id/x"],"demo":true}]]'
        report, prompts, views = self._run([tag, tag, tag, tag, "Selesai"], min_viewed=1, min_demo=1)
        self.assertEqual(len(views), 3)
        self.assertIn("maksimal 3 panggilan view", prompts[4])


class VisionJudge(unittest.TestCase):
    """QC visual Bima: CLI bila kuota ada; bila habis, model karyawan sendiri dengan gambar terlampir; buta = ditolak, tidak dikarang."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.img = os.path.join(self.tmp, "sheet-mobile.png")
        with open(self.img, "wb") as f:
            f.write(b"\x89PNG\r\n")

    def test_api_fallback_when_cli_quota_gone(self):
        vis = _Vis('{"score":8,"blocking":[]}')
        with _Patch(_agy_quota_wait=lambda m: 3600, _agy_run=lambda *a, **k: self.fail("CLI dipakai saat kuota habis")), vis:
            out = server._vision_judge("Buka dan LIHAT gambar berikut di folder kerja: sheet-mobile.png", [("sheet-mobile.png", self.img)],
                                       5, "Bima", cli_models=("gemini",), cli_dir=self.tmp)
        self.assertIn('"score":8', out)
        self.assertEqual(vis.calls[0]["images"], [self.img])
        self.assertIn("LIHAT gambar terlampir", vis.calls[0]["system"])
        self.assertIn("gambar 1 = sheet-mobile.png", vis.calls[0]["user"])

    def test_cli_used_when_available(self):
        vis = _Vis(lambda *a: self.fail("9router dipakai padahal CLI tersedia"), agy='{"score":9,"blocking":[]}')
        with vis:
            self.assertIn('"score":9', server._vision_judge("p", [("a.png", self.img)], 5, "Bima", cli_models=("g",), cli_dir=self.tmp))
        self.assertEqual(vis.calls, [])

    def test_blind_reply_raises(self):
        with _Patch(_agy_quota_wait=lambda m: 3600), _Vis("Maaf, saya tidak dapat melihat gambar."):
            with self.assertRaises(RuntimeError):
                server._vision_judge("p", [("a.png", self.img)], 5, "Bima", cli_models=("g",), cli_dir=self.tmp)


class VisionRoute(unittest.TestCase):
    """Jalur vision otomatis: urutan Gemini → Claude → lainnya dari /models 9router, fallback, istirahat model gagal, model terakhir yang berhasil dicoba dulu."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.img = _jpeg(os.path.join(self.tmp, "a.jpg"))

    def test_models_filtered_and_ordered_from_router_capabilities(self):
        data = {"data": [{"id": i, "owned_by": o, "capabilities": {"vision": v}} for i, o, v in [
            ("gh/gpt-4.1", "gh", True), ("cc/claude-sonnet-5-5", "cc", True), ("ams-hermes", "combo", True),
            ("gc/gemini-3-flash-preview", "gc", True), ("ag/gemini-4-neon", "ag", True), ("gc/gemini-3.1-flash-lite-preview", "gc", True),
            ("openrouter/google/lyria-3-pro-preview", "or", True), ("gh/gpt-5.4-nano", "gh", True), ("deepseek/deepseek-v4", "ds", False)]]}

        class Resp:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                return json.dumps(data).encode()
        server._VISION_LIST.update(at=0.0, models=[])
        import urllib.request as ur
        with _Patch(_vision_router=lambda: ("http://router", "k")), _Patch(ur, urlopen=lambda req, timeout=0: Resp()):
            self.assertEqual(server.vision_models(force=True), ["gc/gemini-3-flash-preview", "cc/claude-sonnet-5-5", "gh/gpt-4.1"])
        server._VISION_LIST.update(at=0.0, models=[])

    def test_vision_combos_listed_separately(self):
        data = {"data": [{"id": "mac-hermes", "owned_by": "combo", "capabilities": {"vision": True}},
                         {"id": "PoolSide", "owned_by": "combo", "capabilities": {"vision": False}},
                         {"id": "gh/gpt-4.1", "owned_by": "gh", "capabilities": {"vision": True}}]}

        class Resp:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                return json.dumps(data).encode()
        server._VISION_LIST.update(at=0.0, models=[], combos=[])
        import urllib.request as ur
        with _Patch(_vision_router=lambda: ("http://router", "k")), _Patch(ur, urlopen=lambda req, timeout=0: Resp()):
            self.assertEqual(server.vision_models(force=True), ["gh/gpt-4.1"])
            self.assertEqual(server.vision_combos(), ["mac-hermes"])
        server._VISION_LIST.update(at=0.0, models=[], combos=[])

    def test_falls_back_and_cools_failed_model_then_sticks_to_winner(self):
        def reply(model, *a):
            return TimeoutError("timed out") if model.startswith("gc/") else "Persegi merah."
        vis = _Vis(reply, models=("gc/gemini-3-flash-preview", "cc/claude-sonnet-5-5", "gh/gpt-4.1"))
        with vis:
            text, model = server.vision_call("", "lihat", [self.img], purpose="uji")
            self.assertEqual((text, model), ("Persegi merah.", "cc/claude-sonnet-5-5"))
            self.assertIn("gc/gemini-3-flash-preview", server._VISION_COOLDOWN)
            server._VISION_COOLDOWN.clear()
            vis.calls.clear()
            server.vision_call("", "lihat lagi", [self.img])
            self.assertEqual(vis.calls[0]["model"], "cc/claude-sonnet-5-5")

    def test_backup_always_tried_when_gemini_and_claude_down(self):
        models = tuple(f"gc/gemini-{i}-flash" for i in range(6)) + ("cc/claude-sonnet-5", "cc/claude-sonnet-5-5", "cc/claude-haiku-5-5", "gh/gpt-4.1")

        def reply(model, *a):
            if model.startswith("cc/"):
                return RuntimeError("HTTP Error 503: Service Unavailable")
            return TimeoutError("timed out") if model.startswith("gc/") else "Segitiga emas, lingkaran marun."
        vis = _Vis(reply, models=models)
        with vis:
            text, model = server.vision_call("", "x", [self.img])
        self.assertEqual(model, "gh/gpt-4.1")
        tried = [c["model"] for c in vis.calls]
        self.assertEqual(len([m for m in tried if not m.startswith("gh/")]), server.VISION_MAX_TRIES)

    def test_after_primary_round_fails_backup_used_directly_then_rechecked(self):
        state = {"gemini_up": False}

        def reply(model, *a):
            if model.startswith("gc/"):
                return "Gemini melihat." if state["gemini_up"] else RuntimeError("HTTP Error 503")
            return "Cadangan melihat."
        vis = _Vis(reply, models=("gc/gemini-3-flash-preview", "gh/gpt-4.1"))
        with vis:
            self.assertEqual(server.vision_call("", "x", [self.img])[1], "gh/gpt-4.1")
            vis.calls.clear()
            server._VISION_COOLDOWN.clear()
            self.assertEqual(server.vision_call("", "x", [self.img])[1], "gh/gpt-4.1")
            self.assertEqual([c["model"] for c in vis.calls], ["gh/gpt-4.1"])  # tidak menunggu Gemini lagi
            server._VISION_PRIMARY_DOWN["until"] = 0.0  # 10 menit berlalu
            state["gemini_up"] = True
            self.assertEqual(server.vision_call("", "x", [self.img])[1], "gc/gemini-3-flash-preview")

    def test_provider_503_skips_its_other_models(self):
        def reply(model, *a):
            return RuntimeError("HTTP Error 503: Service Unavailable") if model.startswith("cc/") else "ok terlihat"
        vis = _Vis(reply, models=("cc/claude-sonnet-5", "cc/claude-sonnet-5-5", "gc/gemini-3-flash-preview", "gh/gpt-4.1"))
        with vis:
            _text, model = server.vision_call("", "x", [self.img])
        self.assertEqual([c["model"] for c in vis.calls], ["cc/claude-sonnet-5", "gc/gemini-3-flash-preview"])
        self.assertEqual(model, "gc/gemini-3-flash-preview")

    def test_blind_or_invalid_reply_tries_next_model(self):
        replies = {"gc/gemini-3-flash-preview": "Maaf, saya tidak dapat melihat gambar.", "gh/gpt-4.1": "CATATAN VISUAL: merah"}
        with _Vis(lambda m, *a: replies[m]):
            text, model = server.vision_call("", "x", [self.img], validate=lambda t: t.startswith("CATATAN VISUAL"))
        self.assertEqual(model, "gh/gpt-4.1")

    def test_all_fail_raises_and_no_images_raises(self):
        with _Vis(lambda m, *a: RuntimeError("503")):
            with self.assertRaises(RuntimeError) as cm:
                server.vision_call("", "x", [self.img])
            self.assertIn("Semua model vision gagal", str(cm.exception))
            with self.assertRaises(RuntimeError):
                server.vision_call("", "x", [os.path.join(self.tmp, "tidak-ada.jpg")])

    def test_ceo_attachment_uses_vision_route(self):
        with _Vis("Tangkapan layar dasbor, angka 12 order."):
            out = server.describe_images_via_connected_vision([{"isImage": True, "absPath": self.img}], "cek ini")
        self.assertIn("gc/gemini-3-flash-preview", out)
        self.assertIn("12 order", out)


class VisionCliSteps(unittest.TestCase):
    """Langganan CLI didahulukan: Antigravity → Claude Code CLI → 9router."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.img = _jpeg(os.path.join(self.tmp, "a.jpg"))

    def test_order_agy_then_claude_cli_then_router(self):
        with _Vis("dari router", agy="dari Antigravity", claude="dari Claude CLI") as vis:
            self.assertEqual(server.vision_call("", "x", [self.img]), ("dari Antigravity", "agy"))
        with _Vis("dari router", agy=None, claude="dari Claude CLI"):
            self.assertEqual(server.vision_call("", "x", [self.img]), ("dari Claude CLI", "claude-cli"))
        with _Vis("dari router", agy=RuntimeError("Antigravity CLI: kuota"), claude=None) as vis:
            self.assertEqual(server.vision_call("", "x", [self.img]), ("dari router", "gc/gemini-3-flash-preview"))
        self.assertEqual(len(vis.calls), 1)

    def test_blind_cli_reply_falls_through(self):
        with _Vis("CATATAN VISUAL: merah", agy="Maaf, saya tidak dapat melihat gambar.", claude="tanpa penanda"):
            text, model = server.vision_call("", "x", [self.img], validate=lambda t: t.startswith("CATATAN VISUAL"))
        self.assertEqual(model, "gc/gemini-3-flash-preview")

    def test_agy_skipped_when_quota_gone_and_claude_cli_when_logged_out(self):
        with _Patch(_agy_quota_wait=lambda m: 3600, _agy_run=lambda *a, **k: self.fail("agy dipanggil saat kuota habis")):
            self.assertIsNone(server._vision_agy("", "x", [self.img], ("gemini-4-neon-medium",)))
        with _Patch(find_claude_cli_bin=lambda: "/bin/claude", detect_claude_local_session=lambda force=False: {"logged_in": False},
                    subprocess=None):
            self.assertIsNone(server._vision_claude_cli("", "x", [self.img]))

    def test_agy_models_follow_logged_in_list(self):
        live = [{"agyId": i} for i in ("gemini-4-neon-high", "claude-opus-5-5-medium", "gemini-4-neon-medium", "gemini-pro-orchestrator",
                                       "claude-sonnet-5-5-medium", "gemini-4-hydrogen-low", "gemini-4-neon-xhigh")]
        with _Patch(discover_antigravity_cli_models=lambda force=False: (live, "live_cli")):
            self.assertEqual(server._vision_agy_models(("gemini-4-hydrogen-low", "model-lama-tidak-ada")),
                             ("gemini-4-hydrogen-low", "gemini-4-neon-medium", "claude-sonnet-5-5-medium", "claude-opus-5-5-medium"))  # High/XHigh & orkestrator dilewati
        with _Patch(discover_antigravity_cli_models=lambda force=False: (live, "fallback")):
            self.assertEqual(server._vision_agy_models(("gemini-4-neon-medium",)), ())

    def test_claude_cli_uses_listed_models_in_order(self):
        tried = []

        class P:
            def __init__(self, ok):
                self.returncode, self.stderr = (0, "") if ok else (1, "overloaded")
                self.stdout = '{"result":"CATATAN VISUAL: ok"}' if ok else ""

        class Sub:
            DEVNULL = None
            SubprocessError = Exception

            @staticmethod
            def run(cmd, **k):
                tried.append(cmd[cmd.index("--model") + 1])
                self.assertEqual(cmd[cmd.index("--tools") + 1], "Read")
                return P(len(tried) == 2)
        server._VISION_CLI_DOWN["claude"] = 0.0
        with _Patch(find_claude_cli_bin=lambda: "/bin/claude", detect_claude_local_session=lambda force=False: {"logged_in": True}, subprocess=Sub):
            self.assertEqual(server._vision_claude_cli("", "x", [self.img]), "CATATAN VISUAL: ok")
        self.assertEqual(tried, ["sonnet", "opus"])

    def test_agy_opens_copied_files_in_sandbox_workdir(self):
        seen = {}

        def fake_run(prompt, workdir, models, timeout, **k):
            seen.update(prompt=prompt, files=sorted(os.listdir(workdir)), models=list(models))
            return "CATATAN VISUAL: ok", "conv"
        server._VISION_CLI_DOWN["agy"] = 0.0
        with _Patch(_agy_quota_wait=lambda m: 3600 if m.startswith("claude") else 0, _agy_run=fake_run, AGY_BIN=__file__):
            out = server._vision_agy("sys", "lihat", [self.img], ("gemini-4-neon-medium", "claude-sonnet-5-5-medium"))
        self.assertEqual(out, "CATATAN VISUAL: ok")
        self.assertEqual(seen["files"], ["a.jpg"])
        self.assertEqual(seen["models"], ["gemini-4-neon-medium"])
        self.assertIn("a.jpg", seen["prompt"])


class VisionSettingsCard(unittest.TestCase):
    """Kartu 4. Atur Model Vision: urutan pilihan CEO dipakai lebih dulu, otomatis tetap jadi cadangan."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.img = _jpeg(os.path.join(self.tmp, "a.jpg"))
        self.cfg = {"connections": [], "vision_models": []}
        opts = {"ok": True, "doors": [{"door": "agy", "models": [{"id": "gemini-4-neon-medium"}]},
                                      {"door": "claude", "models": [{"id": "sonnet"}]},
                                      {"door": "router", "models": [{"id": "gh/gpt-4.1"}, {"id": "gc/gemini-3-flash-preview"}]}]}
        self.p = _Patch(load_saved_config=lambda: json.loads(json.dumps(self.cfg)), save_config=lambda d: self.cfg.update(d),
                        vision_options=lambda: dict(opts, order=[f"{d}:{m}" for d, m in server.vision_order()]))
        self.p.__enter__()

    def tearDown(self):
        self.p.__exit__()

    def test_save_validates_against_listed_models(self):
        res = server.vision_settings_save({"order": ["router:gh/gpt-4.1", "claude:sonnet", "router:gh/gpt-4.1"]})
        self.assertTrue(res["ok"], res)
        self.assertEqual(self.cfg["vision_models"], ["router:gh/gpt-4.1", "claude:sonnet"])
        bad = server.vision_settings_save({"order": ["agy:model-karangan"]})
        self.assertFalse(bad["ok"])
        self.assertEqual(self.cfg["vision_models"], ["router:gh/gpt-4.1", "claude:sonnet"])
        self.assertFalse(server.vision_settings_save({"order": "bukan daftar"})["ok"])

    def test_chosen_order_used_first_then_auto_fallback(self):
        self.cfg["vision_models"] = ["router:gh/gpt-4.1", "claude:sonnet"]
        vis = _Vis("CATATAN VISUAL: dari router", agy="dari Antigravity otomatis")
        with vis:
            self.assertEqual(server.vision_call("", "x", [self.img]), ("CATATAN VISUAL: dari router", "router:gh/gpt-4.1"))
        self.assertEqual(vis.calls[0]["model"], "gh/gpt-4.1")
        with _Vis(RuntimeError("HTTP Error 503"), agy="dari Antigravity otomatis", claude=None):
            self.assertEqual(server.vision_call("", "x", [self.img]), ("dari Antigravity otomatis", "agy"))

    def test_chosen_claude_alias_passed_to_cli(self):
        self.cfg["vision_models"] = ["claude:opus"]
        seen = {}

        def fake_cli(*a, aliases=None, **k):
            seen["aliases"] = aliases
            return "dari Opus"
        with _Vis("router"), _Patch(_vision_claude_cli=fake_cli):
            self.assertEqual(server.vision_call("", "x", [self.img])[1], "claude:opus")
        self.assertEqual(seen["aliases"], ["opus"])

    def test_card_in_model_tab_and_endpoints_wired(self):
        html = open(os.path.join(ROOT, "index.html"), encoding="utf-8").read()
        api = html[html.index('id="settings-panel-API"'):html.index("<!-- TAB 2: MCP TERHUBUNG -->")]
        self.assertIn("4. Atur Model Vision", api)
        self.assertIn("loadVisionSettings();", html)
        src = open(os.path.join(ROOT, "server.py"), encoding="utf-8").read()
        for route in ('"/api/vision/status"', '"/api/vision/settings"', '"/api/vision/test"'):
            self.assertIn(route, src)


class ClaudeLoginLink(unittest.TestCase):
    """Link login Claude Code dari hyperlink terminal (OSC 8) harus bersih, tanpa '\x07https://...' yang membuat claude.ai menolak."""

    def test_osc8_hyperlink_parsed_to_clean_url(self):
        raw = ("Opening browser to sign in…\r\nIf the browser didn't open, visit:\r\n"
               "\x1b]8;;https://claude.ai/oauth/authorize?z-uEgXH_8\x07https://claude.ai/oauth/authorize?z-uEgXH_8\x1b]8;;\x07\r\nPaste code here if prompted > ")
        for text in (raw, server._TERM_ESC_RE.sub("", raw)):
            self.assertEqual(server._CLAUDE_AUTH_URL_RE.search(text).group(1), "https://claude.ai/oauth/authorize?z-uEgXH_8")
        self.assertNotIn("\x1b", server._TERM_ESC_RE.sub("", raw))

    def test_new_claude_com_link_is_recognised_only_when_complete(self):
        url = "https://claude.com/cai/oauth/authorize?code=true&client_id=abc&redirect_uri=https%3A%2F%2Fplatform.claude.com%2Fcb&state=xyz"
        out = "Opening browser to sign in\u2026\r\nIf the browser didn't open, visit: " + url + "\r\nPaste code here if prompted > "
        self.assertEqual(server._CLAUDE_AUTH_URL_RE.search(out).group(1), url)
        # Keluaran datang per potongan: tautan yang belum utuh tidak boleh dipakai.
        self.assertIsNone(server._CLAUDE_AUTH_URL_RE.search(out[: out.index("&redirect_uri") + 20]))


class PublicMediaLinks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        hq_social.init(self.tmp)
        hq_social.save_config(_cfg())

    def test_base_comes_from_env(self):
        old = os.environ.pop("HQ_PUBLIC_URL", None)
        try:
            self.assertEqual(server.social_media_base(), "")
            os.environ["HQ_PUBLIC_URL"] = "https://hq.luxvite.id"
            self.assertEqual(server.social_media_base(), "https://hq.luxvite.id/")
        finally:
            os.environ.pop("HQ_PUBLIC_URL", None)
            if old is not None:
                os.environ["HQ_PUBLIC_URL"] = old

    def test_signed_link_roundtrip(self):
        url = server.media_public_url("https://hq.luxvite.id/", "content-queue/x/slide-01.png")
        self.assertTrue(url.startswith("https://hq.luxvite.id/media/"))
        sig, rel = url.split("/media/", 1)[1].split("/", 1)
        self.assertTrue(server.media_sig_ok(sig, rel))
        self.assertFalse(server.media_sig_ok(sig, "content-queue/x/slide-02.png"))
        self.assertFalse(server.media_sig_ok("abc", rel))



class TokenScopesShown(unittest.TestCase):
    def test_missing_scopes_listed(self):
        old_load, old_g = hq_social.load_config, hq_social._g
        hq_social.load_config = lambda: {"meta": {"pageToken": "t", "appId": "a", "appSecret": "s"}}
        hq_social._g = lambda m, p, params, base=None: {"data": {"scopes": [s for s in hq_social.NEEDED_SCOPES if s != "instagram_manage_messages"]}}
        try:
            self.assertEqual(hq_social.token_missing_scopes(), ["instagram_manage_messages"])
        finally:
            hq_social.load_config, hq_social._g = old_load, old_g


class TikTokOAuthAndPublishing(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        hq_social.init(self.tmp)
        hq_social.save_config(hq_social._default())

    def test_tiktok_oauth_roundtrip_and_secret_masking(self):
        st = server.tiktok_oauth_start({
            "clientKey": "sbaw_test_key",
            "clientSecret": "tt_super_secret_9988",
            "postMode": "auto",
            "returnTo": "https://studio.luxvite.id/",
        })
        self.assertTrue(st["ok"], st)
        self.assertEqual(st["redirectUri"], "https://studio.luxvite.id/oauth/tiktok/callback")
        self.assertIn("video.publish", st["url"])
        state_val = st["url"].split("state=")[1].split("&")[0]

        def fake_tt_http(method, url, headers=None, form=None, json_body=None):
            if "/oauth/token/" in url:
                self.assertEqual(form["grant_type"], "authorization_code")
                return {"access_token": "act_tt_1111", "refresh_token": "rft_tt_2222", "open_id": "oid_1", "expires_in": 86400, "scope": "user.info.basic,video.publish,video.upload"}
            if "/user/info/" in url:
                return {"data": {"user": {"open_id": "oid_1", "username": "luxvite.id", "display_name": "Luxvite"}}}
            if "/creator_info/query/" in url:
                return {"data": {"privacy_level_options": ["SELF_ONLY"]}}
            raise AssertionError(f"Unexpected URL: {url}")

        old_http = hq_social.tiktok_http_json
        hq_social.tiktok_http_json = fake_tt_http
        try:
            code, html_out = server.tiktok_oauth_callback({"state": state_val, "code": "auth_code_xyz"})
        finally:
            hq_social.tiktok_http_json = old_http
        self.assertEqual(code, 200)
        self.assertIn("@luxvite.id", html_out)
        masked = hq_social.mask_config(hq_social.load_config())
        self.assertTrue(masked["platforms"]["tiktok"]["connected"])
        self.assertEqual(masked["platforms"]["tiktok"]["account"], "@luxvite.id")
        for secret_field in ("clientSecret", "accessToken", "refreshToken"):
            self.assertTrue(masked["tiktok"][secret_field].startswith(hq_social.MASK), secret_field)

    def test_tiktok_publish_sandbox_auto_inbox_and_live_direct_public(self):
        mp4 = os.path.join(self.tmp, "reel.mp4")
        with open(mp4, "wb") as f:
            f.write(b"0" * 4096)
        cfg = hq_social._default()
        cfg["tiktok"] = {
            "clientKey": "sbaw1", "clientSecret": "sec1", "accessToken": "old_tok", "refreshToken": "ref_tok",
            "username": "luxvite.id", "tokenExpiresAt": time.time() - 10, "scope": "user.info.basic,video.publish,video.upload", "postMode": "auto",
        }
        hq_social.save_config(cfg)
        calls = []
        chunks = []
        priv_opts = ["SELF_ONLY"]
        term_status = ["SEND_TO_USER_INBOX"]
        pub_ids = []

        def fake_http(method, url, headers=None, form=None, json_body=None):
            calls.append((method, url, form, json_body))
            if "/oauth/token/" in url:
                return {"access_token": "fresh_tok", "refresh_token": "ref_tok2", "expires_in": 86400}
            if "/creator_info/query/" in url:
                return {"data": {"privacy_level_options": list(priv_opts)}}
            if "/inbox/video/init/" in url or "/post/publish/video/init/" in url:
                return {"data": {"publish_id": "pub_123", "upload_url": "https://open-upload.tiktokapis.com/v1"}}
            if "/status/fetch/" in url:
                return {"data": {"status": term_status[0], "publicaly_available_post_id": list(pub_ids)}}
            raise AssertionError(url)

        old_http, old_put, old_sleep = hq_social.tiktok_http_json, hq_social.tiktok_put_chunk, hq_social._sleep
        hq_social.tiktok_http_json = fake_http
        hq_social.tiktok_put_chunk = lambda u, b, s, t, content_type="video/mp4": chunks.append((u, len(b), s, t)) or 201
        hq_social._sleep = lambda s: None
        try:
            item = {"status": "SIAP_POSTING", "qa": "PASS", "format": "reel", "video": "content-queue/r/reel.mp4", "caption": "Tema Sunda #luxvite"}
            ok, why = hq_social.can_publish(hq_social.load_config(), "tiktok", item)
            self.assertTrue(ok, why)
            # 1) Mode Sandbox -> auto memilih Inbox Draft + me-refresh token kedaluwarsa otomatis
            res1 = hq_social.publish(item, "tiktok", "", local_media_resolver=lambda rel: mp4)
            self.assertTrue(res1["ok"])
            self.assertEqual(res1["delivery"], "inbox")
            self.assertTrue(any("/oauth/token/" in c[1] for c in calls))
            self.assertTrue(any("/inbox/video/init/" in c[1] for c in calls))
            self.assertEqual(chunks[0][1:], (4096, 0, 4096))

            # 2) Akun sudah publik TETAPI audit Direct Post belum lolos -> auto tetap Inbox (direct post ditolak TikTok)
            calls.clear()
            priv_opts[:] = ["PUBLIC_TO_EVERYONE", "SELF_ONLY"]
            res_unaudited = hq_social.publish(item, "tiktok", "", local_media_resolver=lambda rel: mp4)
            self.assertEqual(res_unaudited["delivery"], "inbox")
            self.assertFalse(any("/post/publish/video/init/" in c[1] for c in calls))

            # 3) Audit lolos + akun publik -> auto memakai Direct Post PUBLIC_TO_EVERYONE
            calls.clear()
            cfg_a = hq_social.load_config()
            cfg_a["tiktok"]["directPostAudited"] = True
            hq_social.save_config(cfg_a)
            term_status[:] = ["PUBLISH_COMPLETE"]
            pub_ids[:] = ["7499887766"]
            res2 = hq_social.publish(item, "tiktok", "", local_media_resolver=lambda rel: mp4)
            self.assertEqual(res2["delivery"], "direct_public")
            self.assertEqual(res2["permalink"], "https://www.tiktok.com/@luxvite.id/video/7499887766")
            direct_call = next(c for c in calls if "/post/publish/video/init/" in c[1])
            self.assertEqual(direct_call[3]["post_info"]["privacy_level"], "PUBLIC_TO_EVERYONE")
        finally:
            hq_social.tiktok_http_json, hq_social.tiktok_put_chunk, hq_social._sleep = old_http, old_put, old_sleep

    def test_tiktok_composer_enforces_ux_audit_rules(self):
        mp4 = os.path.join(self.tmp, "demo.mp4")
        with open(mp4, "wb") as f:
            f.write(b"1" * 2048)
        cfg = hq_social._default()
        cfg["tiktok"] = {
            "clientKey": "sbaw1", "clientSecret": "sec1", "accessToken": "tok_live", "refreshToken": "ref_1",
            "username": "luxvite.id", "tokenExpiresAt": time.time() + 7200, "scope": "user.info.basic,video.publish,video.upload",
        }
        hq_social.save_config(cfg)
        # 1) Empty privacy must be rejected (no pre-selected privacy allowed)
        r_no_priv = hq_social.tiktok_composer_publish(mp4, {"deliveryMode": "direct", "title": "Halo", "privacyLevel": ""})
        self.assertFalse(r_no_priv["ok"])
        # 2) Branded content + SELF_ONLY must be rejected
        r_bc_priv = hq_social.tiktok_composer_publish(mp4, {
            "deliveryMode": "direct", "title": "Halo", "privacyLevel": "SELF_ONLY",
            "discloseCommercial": True, "brandedContent": True,
        })
        self.assertFalse(r_bc_priv["ok"])
        self.assertIn("Privat", r_bc_priv["error"])
    def test_tiktok_carousel_uses_photo_mode_with_jpeg_urls(self):
        cq = os.path.join(self.tmp, "content-queue", "c1")
        os.makedirs(cq)
        from PIL import Image
        for n in (1, 2):
            Image.new("RGB", (8, 8), "white").save(os.path.join(cq, f"slide-0{n}.png"))
        cfg = hq_social._default()
        cfg["tiktok"] = {"clientKey": "k", "clientSecret": "s", "accessToken": "t", "refreshToken": "r",
                         "username": "luxvite.id", "tokenExpiresAt": time.time() + 7200,
                         "scope": "user.info.basic,video.publish,video.upload", "postMode": "auto"}
        hq_social.save_config(cfg)
        calls = []

        def fake_http(method, url, headers=None, form=None, json_body=None):
            calls.append((url, json_body))
            if "creator_info" in url:
                return {"data": {"privacy_level_options": ["SELF_ONLY"]}}
            if "content/init" in url:
                return {"data": {"publish_id": "p1"}}
            return {"data": {"status": "SEND_TO_USER_INBOX"}}

        old = hq_social.tiktok_http_json, hq_social._sleep
        hq_social.tiktok_http_json, hq_social._sleep = fake_http, lambda s: None
        try:
            item = {"format": "carousel", "slides": ["content-queue/c1/slide-01.png", "content-queue/c1/slide-02.png"], "caption": "Halo"}
            res = hq_social.publish(item, "tiktok", lambda rel: "https://studio.luxvite.id/media/x/" + rel,
                                    local_media_resolver=lambda rel: os.path.join(self.tmp, rel))
        finally:
            hq_social.tiktok_http_json, hq_social._sleep = old
        self.assertEqual(res["delivery"], "inbox")
        body = next(b for u, b in calls if "content/init" in u)
        self.assertEqual((body["media_type"], body["post_mode"]), ("PHOTO", "MEDIA_UPLOAD"))
        self.assertTrue(all(u.endswith(".tiktok.jpg") for u in body["source_info"]["photo_images"]))
        self.assertTrue(all(u.startswith("https://studio.luxvite.id/") for u in body["source_info"]["photo_images"]))

    def test_tiktok_carousel_public_account_without_audit_goes_to_inbox(self):
        cq = os.path.join(self.tmp, "content-queue", "c2")
        os.makedirs(cq)
        from PIL import Image
        Image.new("RGB", (8, 8), "white").save(os.path.join(cq, "slide-01.png"))
        cfg = hq_social._default()
        cfg["tiktok"] = {"clientKey": "k", "clientSecret": "s", "accessToken": "t", "refreshToken": "r",
                         "username": "luxvite.id", "tokenExpiresAt": time.time() + 7200,
                         "scope": "user.info.basic,video.publish,video.upload", "postMode": "auto"}
        hq_social.save_config(cfg)
        calls = []

        def fake_http(method, url, headers=None, form=None, json_body=None):
            calls.append((url, json_body))
            if "creator_info" in url:
                return {"data": {"privacy_level_options": ["PUBLIC_TO_EVERYONE", "SELF_ONLY"]}}
            if "content/init" in url:
                return {"data": {"publish_id": "p2"}}
            return {"data": {"status": "SEND_TO_USER_INBOX"}}

        old = hq_social.tiktok_http_json, hq_social._sleep
        hq_social.tiktok_http_json, hq_social._sleep = fake_http, lambda s: None
        try:
            item = {"format": "carousel", "slides": ["content-queue/c2/slide-01.png"], "caption": "Halo"}
            res = hq_social.publish(item, "tiktok", lambda rel: "https://studio.luxvite.id/media/x/" + rel,
                                    local_media_resolver=lambda rel: os.path.join(self.tmp, rel))
        finally:
            hq_social.tiktok_http_json, hq_social._sleep = old
        self.assertEqual(res["delivery"], "inbox")
        body = next(b for u, b in calls if "content/init" in u)
        self.assertEqual(body["post_mode"], "MEDIA_UPLOAD")

    def test_instagram_blocked_flag_reroutes_decision(self):
        hq_social.save_config(hq_social._default())
        hq_social.mark_platform_health("instagram", False, "API access blocked.")
        self.assertTrue(hq_social.platform_blocked(hq_social.load_config(), "instagram"))
        hq_social.mark_platform_health("instagram", True)
        self.assertFalse(hq_social.platform_blocked(hq_social.load_config(), "instagram"))
        self.assertTrue(hq_social.error_means_platform_down("API access blocked."))
        self.assertFalse(hq_social.error_means_platform_down("Sudah mencapai batas 3 posting"))


class HomelabOpsAndPublishFixes(unittest.TestCase):
    """Regresi untuk GM publish, pembersihan REJECTED, Telegram auto-detect, browse folder, dan anti-bubar rapat."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.qdir = os.path.join(self.tmp, "content-queue")
        self.adir = os.path.join(self.tmp, "archive")
        self.cdir = os.path.join(self.tmp, "config")
        os.makedirs(self.qdir, exist_ok=True)
        os.makedirs(self.adir, exist_ok=True)
        os.makedirs(self.cdir, exist_ok=True)
        self.old_cfg = hq_social.CONFIG_FILE
        hq_social.CONFIG_FILE = os.path.join(self.cdir, "social_config.json")
        self.p = _Patch(
            DATA_DIR=self.tmp,
            CONTENT_QUEUE_DIR=self.qdir,
            CONTENT_QUEUE_FILE=os.path.join(self.cdir, "content_queue.json"),
            ARCHIVE_DIR=self.adir,
            ARCHIVE_INDEX_FILE=os.path.join(self.cdir, "archive_index.json"),
            TELEGRAM_CONFIG_FILE=os.path.join(self.cdir, "telegram_config.json"),
        )
        self.p.__enter__()

    def tearDown(self):
        self.p.__exit__()
        hq_social.CONFIG_FILE = self.old_cfg
        import shutil as _shutil
        _shutil.rmtree(self.tmp, ignore_errors=True)

    def test_gm_publish_allowed_and_live_status_mentions_local_homelab(self):
        cfg = hq_social._default()
        cfg["tiktok"] = {"accessToken": "tk", "clientKey": "ck", "clientSecret": "cs", "openId": "o1", "username": "luxvite.id", "displayName": "Luxvite"}
        cfg["meta"] = {"igUserId": "123", "pageToken": "pt", "igUsername": "luxvite.id"}
        cfg["firstPostApproved"] = {"tiktok": True}
        hq_social.save_config(cfg)
        hq_social.mark_platform_health("instagram", False, "API access blocked.")
        line = server.social_live_status_line()
        self.assertIn("terblokir API Meta", line)
        self.assertIn("Video MP4 + Carousel Foto", line)
        self.assertIn("TIDAK bergantung pada VPS luxvite.id", line)

        server.save_content_queue([{"id": "q1", "status": "SIAP_POSTING", "format": "reel", "video": "content-queue/v1/a.mp4", "qa": "PASS"}])
        with _Patch(execute_social_publish=lambda qid, plat: {"ok": True, "id": "p_ok", "permalink": "https://tiktok.com/@luxvite.id/video/1"}):
            ok, msg = server.social_tool("publish", {"queueId": "q1", "platform": "tiktok"}, 0, "Raka", "EXECUTIVE")
        self.assertTrue(ok, msg)
        self.assertIn("Terbit di tiktok", msg)

    def test_rerouted_publish_records_where_it_really_went(self):
        """Konten Instagram yang dialihkan ke TikTok tidak boleh tetap tercatat sebagai tayang di Instagram."""
        server.save_content_queue([{"id": "q9", "platform": "instagram", "status": "SIAP_POSTING", "format": "reel", "video": "content-queue/v1/a.mp4"}])
        with _Patch(hq_social, can_publish=lambda *a: (True, ""), publish=lambda *a, **k: {"ok": True, "id": "x", "permalink": "", "delivery": "inbox"}):
            self.assertTrue(server.execute_social_publish("q9", "tiktok")["ok"])
        item = server.load_content_queue()[0]
        self.assertEqual((item["platform"], item["plannedPlatform"]), ("tiktok", "instagram"))

    def test_memory_folder_from_another_computer_is_ignored(self):
        """Pengaturan yang disalin dari Mac tidak boleh membuat folder /Users/... di server."""
        cfg_file = os.path.join(self.cdir, "memory_config.json")
        foreign = os.path.join(self.tmp, "Users", "orang-lain", "memory")
        with open(cfg_file, "w", encoding="utf-8") as fh:
            json.dump({"vaultPath": foreign}, fh)
        with _Patch(server, MEMORY_CONFIG_FILE=cfg_file):
            self.assertEqual(server.load_memory_config()["vaultPath"], server.DEFAULT_MEMORY_DIR)
        self.assertFalse(os.path.exists(foreign))

    def test_social_team_sees_and_moves_the_schedule(self):
        server.save_content_queue([{"id": "q7", "platform": "instagram", "status": "SIAP_POSTING", "postTime": "2099-01-01 12:00"}])
        ok, out = server.social_tool("queue", {}, 17, "Senna", "SOCIAL")
        self.assertIn("2099-01-01 12:00", out)
        ok, msg = server.social_tool("schedule", {"queueId": "q7", "postTime": "2099-01-03 19:00"}, 17, "Senna", "SOCIAL")
        self.assertTrue(ok, msg)
        item = server.load_content_queue()[0]
        self.assertEqual((item["postTime"], item["postDate"]), ("2099-01-03 19:00", "2099-01-03"))
        self.assertFalse(server.social_tool("schedule", {"queueId": "q7", "postTime": "2020-01-01 10:00"}, 17, "Senna", "SOCIAL")[0])
        self.assertFalse(server.social_tool("schedule", {"queueId": "q7", "postTime": "2099-01-04 19:00"}, 29, "Tika", "FINANCE")[0])

    def _tiktok_cfg(self, **extra):
        cfg = hq_social._default()
        cfg["tiktok"] = {"accessToken": "tk", "clientKey": "ck", "clientSecret": "cs", "openId": "o1", "username": "luxvite.id", **extra}
        cfg["firstPostApproved"] = {"tiktok": True}
        hq_social.save_config(cfg)
        server._TIKTOK_VIS_CACHE.clear()

    def test_status_line_says_tiktok_public_but_audit_pending(self):
        self._tiktok_cfg()
        calls = []
        def creator(tok):
            calls.append(tok)
            return {"privacy_level_options": ["PUBLIC_TO_EVERYONE", "MUTUAL_FOLLOW_FRIENDS", "SELF_ONLY"]}
        with _Patch(hq_social, tiktok_creator_info=creator):
            line = server.social_live_status_line()
            line2 = server.social_live_status_line()
        self.assertIn("AKUN TIKTOK PUBLIK", line)
        self.assertIn("audit Direct Post belum disetujui", line)
        self.assertNotIn("hanya pengikut", line.lower())
        self.assertEqual(len(calls), 1, "hasil creator_info harus di-cache, bukan dipanggil tiap prompt")
        self.assertIn("AKUN TIKTOK PUBLIK", line2)

    def test_status_line_audit_flag_removes_restriction_warning(self):
        self._tiktok_cfg(directPostAudited=True)
        with _Patch(hq_social, tiktok_creator_info=lambda tok: {"privacy_level_options": ["PUBLIC_TO_EVERYONE", "SELF_ONLY"]}):
            line = server.social_live_status_line()
        self.assertIn("AKUN TIKTOK PUBLIK", line)
        self.assertNotIn("belum disetujui", line)

    def test_status_line_account_not_public_yet(self):
        self._tiktok_cfg()
        with _Patch(hq_social, tiktok_creator_info=lambda tok: {"privacy_level_options": ["FOLLOWER_OF_CREATOR", "SELF_ONLY"]}):
            line = server.social_live_status_line()
        self.assertIn("BELUM publik", line)
        self.assertNotIn("AKUN TIKTOK PUBLIK", line)

    def test_status_line_makes_no_claim_when_creator_info_fails(self):
        self._tiktok_cfg()
        def boom(tok):
            raise hq_social.GraphError("network down")
        with _Patch(hq_social, tiktok_creator_info=boom):
            line = server.social_live_status_line()
        self.assertIn("TikTok", line)
        self.assertNotIn("AKUN TIKTOK PUBLIK", line)
        self.assertNotIn("BELUM publik", line)

    def test_per_turn_limits_are_raised_and_prompt_matches_constants(self):
        self.assertEqual(server.VIEW_MAX_CALLS_PER_TURN, 3)
        self.assertEqual(server.TEAM_ASK_MAX_PER_TURN, 3)
        self.assertEqual(server.TEAM_PROPOSE_MAX_PER_TURN, 2)
        self.assertEqual(server.SOCIAL_OTHER_MAX_PER_TURN, 5)
        self.assertEqual(server.SOCIAL_PUBLISH_MAX_PER_TURN, 1)  # posting tetap 1 per giliran (aman)
        self.assertEqual(server.TEAM_MEETING_MAX_PER_TURN, 1)
        ctx, _ = server.build_dynamic_mcp_context_with_trace("halo", room="SOCIAL", agent_id=17)
        self.assertIn(f"maks. {server.TEAM_ASK_MAX_PER_TURN} pertanyaan, {server.TEAM_PROPOSE_MAX_PER_TURN} usulan, "
                      f"{server.TEAM_MEETING_MAX_PER_TURN} rapat per giliran", ctx)

    def test_every_employee_prompt_forbids_inventing_tools(self):
        for room, aid in (("SOCIAL", 17), ("EXECUTIVE", 10), ("ENGINEERING", 22)):
            ctx, _ = server.build_dynamic_mcp_context_with_trace("halo", room=room, agent_id=aid)
            self.assertIn("jangan mengarang endpoint, skrip, atau opsi", ctx, room)

    def test_delete_rejected_queue_dir_purges_and_protects_system_dirs(self):
        bad_dir = os.path.join(self.qdir, "20261214-ditolak")
        sys_dir = os.path.join(self.qdir, "_contoh-visual")
        os.makedirs(bad_dir, exist_ok=True)
        os.makedirs(sys_dir, exist_ok=True)
        with open(os.path.join(bad_dir, "slide.png"), "wb") as f:
            f.write(b"x")
        res = server.delete_rejected_queue_dir("content-queue/20261214-ditolak", "id-rej")
        self.assertTrue(res["ok"])
        self.assertFalse(os.path.exists(bad_dir))
        res_sys = server.delete_rejected_queue_dir("content-queue/_contoh-visual", "")
        self.assertFalse(res_sys["ok"])
        self.assertTrue(os.path.isdir(sys_dir))

    def test_telegram_autodetect_replaces_bot_username_with_numeric_chat_id(self):
        with server._TELEGRAM_LOCK:
            server._save_telegram_config_unlocked({"enabled": True, "botToken": "123:ABC", "chatId": "@Luxvitebot"})
        sent = []

        def fake_api(tok, method, payload=None, timeout=12):
            if method == "getMe":
                return {"ok": True, "result": {"username": "Luxvitebot"}}
            if method == "getUpdates":
                return {"ok": True, "result": [{"message": {"chat": {"id": 99887766, "type": "private"}, "from": {"is_bot": False}}}]}
            if method == "sendMessage":
                sent.append(payload)
                return {"ok": True, "result": {"message_id": 1}}
            return {"ok": False}

        with _Patch(_telegram_api_call=fake_api):
            res = server.send_telegram_test_message()
        self.assertTrue(res["ok"], res)
        self.assertEqual(res.get("autoDetectedChatId"), "99887766")
        self.assertEqual(server.load_telegram_config().get("chatId"), "99887766")
        self.assertEqual(sent[0]["chat_id"], "99887766")

    def test_browse_server_folders_lists_subdirs(self):
        res = server.browse_server_folders(self.tmp)
        self.assertTrue(res["ok"])
        names = [d["name"] for d in res["dirs"]]
        self.assertIn("content-queue", names)
        self.assertIn("archive", names)

    def test_maybe_dismiss_idle_townhall_skips_when_chat_job_running(self):
        stale_world = {"inTownHallMeeting": True, "townhallSetAt": 1.0, "townhallLastActiveAt": 1.0}
        with _Patch(_has_active_chat_job=lambda: True):
            out = server.maybe_dismiss_idle_townhall(stale_world, idle_sec=10)
        self.assertTrue(out["inTownHallMeeting"])

    def test_ceo_natural_language_dismiss_detection(self):
        for phrase in ("rapat selesai ya", "silahkan balik kerja", "Kembali bekerja semua", "bubar rapat", "lanjut kerja", "kembali ke meja"):
            self.assertTrue(server._detect_ceo_dismiss_intent(phrase), phrase)
        for non_phrase in ("Raka ada aktivitas apa malam ini?", "coba cek antrean TikTok", "buat jadwal konten 7 hari"):
            self.assertFalse(server._detect_ceo_dismiss_intent(non_phrase), non_phrase)


class PageAndThreadsStats(unittest.TestCase):
    def setUp(self):
        self.old = hq_social.load_config, hq_social._g
        hq_social.load_config = lambda: {"meta": {"pageId": "P1", "pageToken": "t", "threadsUserId": "T1", "threadsToken": "tt"}}

    def tearDown(self):
        hq_social.load_config, hq_social._g = self.old

    def test_page_stats_sum_daily_values(self):
        def fake(m, path, params, base=None):
            if path == "P1":
                return {"followers_count": 7}
            return {"data": [{"name": "page_media_view", "values": [{"value": 3}, {"value": 4}]}]}
        hq_social._g = fake
        self.assertEqual(hq_social.page_insights(), {"followers": 7, "page_media_view": 7})

    def test_page_stats_without_permission_report_no_zero(self):
        def fake(m, path, params, base=None):
            if path == "P1":
                return {"followers_count": 2}
            return {"data": []}
        hq_social._g = fake
        self.assertEqual(hq_social.page_insights(), {"followers": 2})

    def test_threads_stats_read_both_shapes(self):
        def fake(m, path, params, base=None):
            if params["metric"] == "followers_count":
                return {"data": [{"name": "followers_count", "total_value": {"value": 5}}]}
            return {"data": [{"name": "views", "values": [{"value": 10}, {"value": 1}]}, {"name": "likes", "total_value": {"value": 2}}]}
        hq_social._g = fake
        self.assertEqual(hq_social.threads_insights(), {"views": 11, "likes": 2, "followers_count": 5})



class PageAudit(unittest.TestCase):
    DATA = {"url": "https://luxvite.id", "status": 200, "complete": True, "requests": 76, "totalBytes": 3 * 1048576,
            "perf": {"ttfb": 650, "fcp": 4100, "lcp": 4500, "cls": 0.02, "load": 4800}, "byType": {"Image": 2500000, "Script": 350000},
            "a11y": {"noAlt": ["a.jpg"], "nameless": [], "smallTargets": [], "tinyText": 43, "oversized": [], "lang": "id", "title": "T",
                     "description": "", "h1": 1, "overflowX": False, "zoomBlocked": False},
            "failed": [{"url": "https://luxvite.id/x.png", "why": "404"}], "failedCount": 1, "consoleErrors": [], "heaviest": []}

    def test_report_flags_only_what_is_bad(self):
        text = server.format_page_audit(self.DATA)
        for part in ("lambat, batas baik 2.5 dtk", "berat untuk HP", "1 gambar tanpa teks alt", "meta deskripsi kosong", "x.png (404)"):
            self.assertIn(part, text)
        self.assertNotIn("mengganggu", text)
        self.assertNotIn("zoom", text)

    def test_internal_addresses_are_refused(self):
        for url in ("http://127.0.0.1:8000/", "http://192.168.1.20/", "file:///etc/passwd"):
            ok, msg = server.audit_page(url)
            self.assertFalse(ok, url)
            self.assertIn("DITOLAK", msg)

    def test_only_web_building_teams_are_told_about_it(self):
        self.assertIn('"source":"audit"', server.build_dynamic_mcp_context_with_trace("cek halaman", room="ENGINEERING")[0])
        self.assertNotIn('"source":"audit"', server.build_dynamic_mcp_context_with_trace("cek halaman", room="FINANCE")[0])

if __name__ == "__main__":
    unittest.main()
