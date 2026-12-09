# Media Sosial (Meta) + Alat Lihat Visual — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Staff can publish to Instagram, Facebook Page, and Threads, read their own and competitors' statistics, research hashtags, read comments, and *see* images and public web pages. All of it is configured from a new "Media Sosial" settings card.

**Architecture:** A new module `hq_social.py` holds the config store and the Graph API client. HTTP is injectable so tests run without the network. `server.py` wires it in four places:
- tool-loop sources `social` and `view`
- the CEO-approval kind `SOCIAL_PUBLISH`
- `/api/social/*` endpoints
- one daily autopilot step

The page screenshot is a small puppeteer script next to the existing Visual Studio scripts. The UI is one card in `index.html`.

**Tech Stack:** Python 3.9 stdlib (urllib), Pillow (already used), Node + puppeteer-core (already in `tools/reel-factory/node_modules`), vanilla JS/Tailwind in `index.html`, unittest.

**Spec:** `docs/superpowers/specs/2026-12-09-media-sosial-meta-dan-view-design.md`

## Global Constraints
- Graph base `https://graph.facebook.com/v25.0`; Threads base `https://graph.threads.net/v1.0`. Each lives in one constant in `hq_social.py`.
- Secrets live only in `config/social_config.json` (git-ignored by `config/*.json`). The browser receives only `mask_config()` output.
- Publish requires a queue item with `status == "SIAP_POSTING"` and `qa` starting with `"PASS"`. The default daily limit is `3` per platform. The first post per platform goes to CEO approval.
- Hashtag Search: maximum `30` unique hashtags per rolling 7 days.
- `view`: maximum `6` URLs per turn; only http/https; refuse localhost, private, and link-local IPs; images at most 8 MB. Page shots: mobile 390×844 ×3 screens and desktop 1366×900 ×1. Reference thumbnails are 480 px wide JPEG.
- Do not change model assignments or fallback; `view` uses the staff member's own model through `run_agent_llm_unified`.
- All UI copy is in Indonesian. Do not commit (the user decides).

## Review Focus
1. Media URL not configured → publish returns a clear Indonesian refusal and no Graph call is made (test in Task 1).
2. Graph returns an error JSON (expired token, code 190) → a readable message, and the status shows "perlu sambung ulang"; nothing crashes (Task 1).
3. `view` given `http://192.168.x.x/...` or `file://` → refused (SSRF) (Task 2).
4. The staff model replies that it cannot see the image → the tool reports so instead of passing invented text along (Task 2).
5. The browser save after the mask round-trip → masked secrets (`••••1234`) posted back must not overwrite real secrets (Task 4).

---

### Task 1: `hq_social.py` — config store + Meta Graph client

**Files:**
- Create: `hq_social.py`
- Test: `tests/test_social.py`

**Interfaces:**
- Produces:
  - `CONFIG_FILE` (set by `init(config_dir)`)
  - `load_config() -> dict`, `save_config(cfg: dict) -> None`
  - `mask_config(cfg) -> dict`: secrets become `"••••" + last4`; per platform `{connected, account, expiresAt}`
  - `merge_settings(cfg, incoming: dict) -> dict`: ignores values starting with `"••••"`
  - `class GraphError(Exception)` with `.code`
  - `http_json(method, url, params) -> dict`, a module-level injectable used by every call
  - `meta_connect(app_id, app_secret, user_token, threads_token="") -> dict`: exchanges for a long-lived user token, reads `/me/accounts?fields=id,name,access_token,instagram_business_account{id,username}`, stores page and IG ids and tokens, and exchanges the Threads token with `th_exchange_token`
  - `meta_test() -> dict` returning `{ig:{ok,account|error}, fb:{...}, threads:{...}}`
  - `publish(item: dict, platform: str, media_base: str) -> dict` returning `{ok, id, permalink}`. `platform` is one of `instagram|facebook|threads`. `item` is a content-queue row (`format` is `carousel|feed|reel`, plus `slides`, `video`, `caption`).
  - `can_publish(cfg, platform, item) -> (bool, str)`: checks connected, media base set, QA PASS, SIAP_POSTING, and the daily limit
  - `record_post(cfg, platform, res)`
  - `ig_insights(limit=25) -> list[dict]`: per post `{id, caption, media_type, timestamp, permalink, like_count, comments_count, reach, saved, shares, views}`
  - `ig_competitor(username) -> dict`: `business_discovery` with `followers_count, media_count, media(12){caption,like_count,comments_count,timestamp,media_type,media_url,thumbnail_url,permalink}`
  - `ig_hashtag(tag, kind="top") -> list[dict]`: raises if the quota is exhausted, and logs into `cfg["hashtagLog"]`
  - `ig_comments(limit=10) -> list[dict]`: comments on the latest posts plus `/tags` mentions
  - `engagement_rate(post, followers) -> float`: (like + comments + saved + shares) / reach, or / followers when reach is missing; 4 decimals

- [ ] **Step 1: Write failing tests** in `tests/test_social.py`. A `FakeHttp` records `(method, url, params)` and returns scripted dicts by URL substring. Tests:
  - `test_mask_hides_secrets`: `mask_config({"meta":{"appSecret":"abcd1234","pageToken":"EAAxyz9876"}})["meta"]["appSecret"] == "••••1234"`, and no raw token appears anywhere in `json.dumps(mask)`
  - `test_merge_keeps_secret_when_masked`: merging `{"meta":{"appSecret":"••••1234"}}` keeps `"abcd1234"`
  - `test_connect_stores_page_and_ig`: FakeHttp `/oauth/access_token` → `{"access_token":"LL","expires_in":5184000}`; `/me/accounts` → page `{"id":"P1","name":"Luxvite.id","access_token":"PT","instagram_business_account":{"id":"IG1","username":"luxvite.id"}}`. Assert `cfg["meta"]["igUserId"] == "IG1"` and `pageToken == "PT"`.
  - `test_publish_refused_without_media_base`: `can_publish` returns `(False, msg)` with `"URL publik media"` in msg, and FakeHttp saw zero calls
  - `test_publish_refused_without_qa_pass` and `test_daily_limit`: 3 records today → the 4th is refused with `"batas"`
  - `test_ig_carousel_flow`: 3 slides → 3 child POSTs with `is_carousel_item=true`, one parent with `media_type=CAROUSEL` and `children="c1,c2,c3"`, then `media_publish`, then a permalink GET. The returned permalink matches. `image_url` is `media_base.rstrip('/') + '/' + slide`.
  - `test_reel_polls_until_finished`: status `IN_PROGRESS` then `FINISHED`, then publish (with `time.sleep` patched)
  - `test_threads_text_image`: POST `/threads` `media_type=IMAGE`, then `/threads_publish`
  - `test_graph_error_readable`: FakeHttp raises `GraphError("Error validating access token", code=190)` → `meta_test()["ig"]["error"]` contains `"sambung ulang"`
  - `test_hashtag_quota`: 30 distinct tags logged within 7 days → the 31st raises GraphError with `"30 hashtag"`; a repeat of a logged tag is allowed
  - `test_engagement_rate`: `{"like_count":10,"comments_count":2,"saved":3,"shares":1,"reach":200}` → `0.08`
- [ ] **Step 2: Run** `python3 -m unittest tests.test_social -v` → FAIL (module missing)
- [ ] **Step 3: Implement `hq_social.py`.** Notes:
  - `http_json` uses urllib: GET puts params in the query; POST sends form-encoded params. On HTTP error, parse `{"error":{"message","code"}}` into `GraphError`.
  - Code 190 maps to the message "token kedaluwarsa/tidak valid, perlu sambung ulang".
  - Facebook multi-photo: unpublished `/photos` (`published=false`) per slide, then `/feed` with `attached_media[i]={"media_fbid":id}`. Video uses `/videos` with `file_url`.
  - `init(config_dir)` sets `CONFIG_FILE`; writes go through tmp + `os.replace`.
- [ ] **Step 4: Run** `python3 -m unittest tests.test_social -v` → PASS

### Task 2: `view` — see images and public web pages

**Files:**
- Create: `tools/visual-studio/snap-url.js`
- Modify: `server.py` (new functions near `_load_attachment_image_b64`)
- Test: `tests/test_social.py` (class `ViewTool`)

**Interfaces:**
- Consumes: `run_agent_llm_unified(..., attachments=[{"absPath","mimeType"}])` (existing), `_node_bin()` (existing)
- Produces:
  - `view_url_allowed(url) -> (bool, str)`
  - `view_capture(url, out_dir) -> list[str]` (image paths)
  - `view_visual(urls, agent_id, room, agent_name, purpose="") -> (bool, str)`
  - `VIEW_MAX_PER_TURN = 6`
  - `REFERENCE_DIR = memory/riset/referensi`

- [ ] **Step 1: Write failing tests:**
  - `test_blocks_private_and_non_http`: `file:///etc/passwd`, `http://127.0.0.1/`, `http://192.168.100.83/x`, `http://169.254.169.254/` → False. `https://example.com/a.jpg` → True (DNS resolution patched to a public IP).
  - `test_view_sends_attachments_and_saves_reference`: patch `view_capture` to return one temp JPEG, and patch `run_agent_llm_unified` to assert `attachments[0]["absPath"]` exists and return `"Palet krem-emas, ornamen songket, tipografi serif besar."`. Assert ok, the text is in the result, and `REFERENCE_DIR` holds one `.jpg` plus one `.md` whose content includes the source URL.
  - `test_view_reports_blind_model`: the model returns `"Maaf, saya tidak dapat melihat gambar."` → ok False and msg contains `"tidak bisa melihat gambar"`; no `.md` is saved
  - `test_view_limit`: 8 URLs → only 6 captured
- [ ] **Step 2: Run** → FAIL
- [ ] **Step 3: Implement.**
  - `snap-url.js <url> <outDir>` uses `withBrowser` from `./browser`:
    - mobile 390×844 (deviceScaleFactor 2, iPhone UA): `goto` with `waitUntil:"networkidle2"`, timeout 30 s, then 3 screenshots, scrolling one viewport each, as `m-1.jpg..m-3.jpg` (JPEG quality 80)
    - desktop 1366×900: `d-1.jpg`
    - print the JSON list of files
  - `view_capture`:
    - a URL with an image extension, or a response with `Content-Type: image/*`, is downloaded directly (8 MB cap)
    - otherwise run `snap-url.js` with a 60 s timeout
  - Blind detection regex: `tidak (dapat|bisa) melihat|cannot see|can't see|unable to view|tidak ada gambar`
  - Reference save: Pillow resizes to width 480, and the `.md` holds title, source URL, staff, date, and notes
- [ ] **Step 4: Run** → PASS. Then run `node tools/visual-studio/snap-url.js https://luxvite.id /tmp/snaptest`: it prints 4 files that exist.

### Task 3: Tool-loop wiring, tool catalog, approval kind, Senna critique fallback

**Files:**
- Modify: `server.py`:
  - dispatcher near `if src == "team":` (≈ line 10953)
  - catalog near `"\nALAT DISKUSI TIM"` (≈ line 5259)
  - `_execute_approved_agent_action` (≈ line 9024)
  - `critique_visual` (≈ line 10271)
- Test: `tests/test_social.py` (class `SocialToolLoop`)

**Interfaces:**
- Consumes: Task 1 functions, Task 2 `view_visual`, `_queue_agent_action_for_ceo_approval(kind, title, detail, payload, room, agent_id, agent_name)` (existing), `load_content_queue/save_content_queue` (existing)
- Produces:
  - `social_tool(action, args, agent_id, agent_name, room) -> (bool, str)`
  - `execute_social_publish(queue_id, platform) -> dict`, which marks the item `POSTED` with `permalink` and `postedAt`, and is used by the approval executor

- [ ] **Step 1: Write failing tests:**
  - `test_publish_first_post_goes_to_ceo`: `firstPostApproved` is empty → `social_tool("publish", {"queueId":"q1","platform":"instagram"}, ...)` returns ok with `"menunggu ACC"`, a `pendingApprovals` item has `kind == "SOCIAL_PUBLISH"`, and `hq_social.publish` was not called
  - `test_publish_after_first_runs_and_marks_posted`: `firstPostApproved.instagram = True` → publish is called (patched) and the queue item becomes `POSTED` with the permalink
  - `test_approved_action_executes_publish`: `_execute_approved_agent_action({"kind":"SOCIAL_PUBLISH","payload":{"queueId":"q1","platform":"instagram"}})` → publish is called and `firstPostApproved.instagram` becomes True
  - `test_tool_loop_dispatches_social_and_view`: a fake model emits `[[TOOL_CALL:{"source":"view","urls":["https://example.com/a.jpg"]}]]` → `view_visual` is called once and a `VIEW` entry appears in `executed_tools`
  - `test_catalog_lists_social_tools`: the FINANCE context does not contain `"social.publish"`; the SOCIAL context contains `"social.publish"`, `"social.competitor"`, and `"\"source\":\"view\""`; the THEMES context contains `view` and `social.competitor` but not `social.publish`
  - `test_critique_visual_uses_api_when_cli_quota`: `_agy_quota_wait` > 0 → `critique_visual` calls `run_agent_llm_unified` with attachments, and the result is parsed as before
- [ ] **Step 2: Run** → FAIL
- [ ] **Step 3: Implement.**
  - Actions: `publish|insights|competitor|hashtag|comments`. Each per-turn counter is at most 2 (publish at most 1). Results are compressed to about 2500 chars for the model.
  - Catalog line, per department: SOCIAL gets all tools; THEMES and GROWTH get `competitor`, `hashtag`, `insights`, `view`; others get none. When Meta is not connected, the catalog says so and lists only `view`.
- [ ] **Step 4: Run** `python3 -m unittest tests.test_social -v` → PASS

### Task 4: Endpoints + "Media Sosial" settings card

**Files:**
- Modify: `server.py`: GET handler (`/api/social/status`), POST handler (`/api/social/meta/save`, `/api/social/test`, `/api/social/settings`), behind the same auth check as other settings endpoints
- Modify: `index.html`: a new card after the "1. Koneksi API Key" block (≈ line 1772), plus JS `loadSocialStatus()`, `saveMetaConnection()`, `testSocial()`, `saveSocialSettings()`
- Test: `tests/test_social.py` (class `SocialEndpoints`), via the server handler helpers or by direct function calls

**Interfaces:**
- Consumes: `hq_social.mask_config`, `merge_settings`, `meta_connect`, `meta_test`
- Produces: JSON `{ok, social: mask_config(cfg)}` on every endpoint

- [ ] **Step 1: Write failing tests:**
  - `test_status_never_leaks_tokens`: the response JSON contains no raw `pageToken` or `appSecret`
  - `test_settings_roundtrip_masked`: POST the masked settings back with a changed `dailyLimit: 5` → the secret is unchanged and the limit is 5
  - `test_competitors_normalized`: input `"@kompetitor_a, kompetitorB\n https://instagram.com/kompetitor_c/"` → `["kompetitor_a","kompetitorb","kompetitor_c"]`
  - `test_ui_has_social_card`: `index.html` contains `id="social-settings-card"`, `saveMetaConnection(`, and the text `Segera` for TikTok
- [ ] **Step 2: Run** → FAIL
- [ ] **Step 3: Implement.** Card layout follows the spec sketch:
  - Meta inputs: App ID, App Secret, Token pengguna, Token Threads (optional)
  - a "Simpan & Sambung" button
  - status rows IG/FB/Threads with an "Uji" button
  - fields for URL publik media and Batas posting/hari, and a textarea for the competitor list
  - a grey row: TikTok · YouTube · Lewat MCP (Postiz) — Segera
  - a 4-step helper text for getting the token from Graph API Explorer, with permissions `pages_show_list, pages_read_engagement, pages_manage_posts, instagram_basic, instagram_content_publish, instagram_manage_insights, instagram_manage_comments, business_management`
  - In the content queue UI, a POSTED item shows "Lihat postingan ↗" linking to its permalink.
- [ ] **Step 4: Run tests** → PASS

### Task 5: Daily pull of stats and competitors into memory

**Files:**
- Modify: `server.py`: a new `run_social_daily_pull(force=False) -> dict`, plus a call in the autopilot `_loop` next to the auto-meeting step, guarded by a date state in `social_config.json` (`lastPullDate`; competitors only when `lastCompetitorWeek` differs)
- Test: `tests/test_social.py` (class `DailyPull`)

**Interfaces:**
- Consumes: `ig_insights`, `ig_competitor`, `engagement_rate`, `_prepend_markdown_bullet_under_heading` (existing)
- Produces: the section `## 📈 Performa & Kompetitor` in `memory/DEPT-SOCIAL.md` (created if missing; newest entry first; at most `MEMORY_RECENT_ITEMS`)

- [ ] **Step 1: Write failing tests:**
  - `test_pull_writes_top_and_bottom_posts`: 6 fake posts → the memory note gets a bullet with the date, the 3 best and 2 worst by engagement rate (shown as %), and the best format and hour
  - `test_pull_skips_when_not_connected`: result `{"ok":False,"skipped":"belum tersambung"}` and the file is unchanged
  - `test_pull_once_per_day`: a second call on the same day returns skipped
- [ ] **Step 2: Run** → FAIL
- [ ] **Step 3: Implement.** The loop step runs in a daemon thread so the 15 s loop never blocks.
- [ ] **Step 4: Run** → PASS

### Task 6: Full verification

- [ ] Run `python3 -m unittest discover -s tests`. Expect all tests to pass (82 existing + new).
- [ ] Restart the server: `pkill -f "Python -u server.py"`, then start `python3 -u server.py` in the background. Open Pengaturan in the browser pane:
  - the Media Sosial card renders and the status is "belum tersambung"
  - saving the competitor list and the daily limit persists after a reload
- [ ] Live `view` test through the staff chat: ask Bima to look at one public invitation page from the latest theme research. Expect a `VIEW` tool entry and an `.md` in `memory/riset/referensi/`, or an honest "model tidak bisa melihat" if the combo picks a text-only model.
