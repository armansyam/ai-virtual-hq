"""Koneksi Media Sosial HQ: penyimpanan konfigurasi (rahasia tidak pernah dikirim mentah ke browser) dan klien Meta Graph API
(Instagram lewat Facebook Login, Facebook Page, Threads). HTTP lewat `http_json` yang bisa diganti di tes."""
import hashlib
import hmac
import json
import os
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request

GRAPH = "https://graph.facebook.com/v25.0"
THREADS = "https://graph.threads.net/v1.0"
TIKTOK_API = "https://open.tiktokapis.com/v2"
TIKTOK_AUTH_URL = "https://www.tiktok.com/v2/auth/authorize/"
TIKTOK_SCOPES = ("user.info.basic", "video.publish", "video.upload")
PLATFORMS = ("instagram", "facebook", "threads", "tiktok")
HASHTAG_WEEKLY_MAX = 30
DEFAULT_DAILY_LIMIT = 3
SECRET_KEYS = ("appSecret", "pageToken", "threadsToken", "userToken", "threadsAppSecret")
TIKTOK_SECRET_KEYS = ("clientSecret", "accessToken", "refreshToken")
MASK = "••••"
CONFIG_FILE = ""
_sleep = time.sleep


class GraphError(Exception):
    def __init__(self, message, code=None):
        super().__init__(message)
        self.code = code


def init(config_dir):
    global CONFIG_FILE
    CONFIG_FILE = os.path.join(config_dir, "social_config.json")


def _default():
    return {"meta": {}, "tiktok": {}, "dailyLimit": DEFAULT_DAILY_LIMIT,
            "firstPostApproved": {}, "postLog": [], "hashtagLog": [], "lastPullDate": "", "lastCompetitorWeek": ""}


def load_config():
    cfg = _default()
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            cfg.update(data)
    except (OSError, ValueError):
        pass
    return cfg


def save_config(cfg):
    tmp = CONFIG_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    os.replace(tmp, CONFIG_FILE)


def _mask(v):
    v = str(v or "")
    return (MASK + v[-4:]) if v else ""


def platform_status(cfg):
    m = cfg.get("meta") or {}
    tt = cfg.get("tiktok") or {}
    tt_acct = f"@{tt['username']}" if tt.get("username") else (tt.get("displayName") or "")
    return {
        "instagram": {"connected": bool(m.get("igUserId") and m.get("pageToken")),
                      "account": f"@{m['igUsername']}" if m.get("igUsername") else "", "expiresAt": m.get("pageTokenExpiresAt") or 0},
        "facebook": {"connected": bool(m.get("pageId") and m.get("pageToken")), "account": m.get("pageName") or "",
                     "expiresAt": m.get("pageTokenExpiresAt") or 0},
        "threads": {"connected": bool(m.get("threadsUserId") and m.get("threadsToken")),
                    "account": f"@{m['threadsUsername']}" if m.get("threadsUsername") else "", "expiresAt": m.get("threadsTokenExpiresAt") or 0},
        "tiktok": {"connected": bool((tt.get("accessToken") or tt.get("refreshToken")) and tt.get("clientKey") and tt.get("clientSecret")),
                   "account": tt_acct, "expiresAt": tt.get("tokenExpiresAt") or 0, "postMode": tt.get("postMode") or "auto"},
    }


def mask_config(cfg):
    meta = dict(cfg.get("meta") or {})
    for k in SECRET_KEYS:
        if k in meta:
            meta[k] = _mask(meta[k])
    tiktok = dict(cfg.get("tiktok") or {})
    for k in TIKTOK_SECRET_KEYS:
        if k in tiktok:
            tiktok[k] = _mask(tiktok[k])
    today = time.strftime("%Y-%m-%d")
    used = {p: sum(1 for r in cfg.get("postLog") or [] if r.get("platform") == p and str(r.get("date")) == today) for p in PLATFORMS}
    week_tags = {r.get("tag") for r in cfg.get("hashtagLog") or [] if time.time() - float(r.get("ts") or 0) < 7 * 86400}
    return {"meta": meta, "tiktok": tiktok, "platforms": platform_status(cfg),
            "dailyLimit": int(cfg.get("dailyLimit") or DEFAULT_DAILY_LIMIT),
            "firstPostApproved": dict(cfg.get("firstPostApproved") or {}), "postsToday": used,
            "hashtagsThisWeek": len(week_tags), "hashtagWeeklyMax": HASHTAG_WEEKLY_MAX, "lastPullDate": cfg.get("lastPullDate") or ""}


def normalize_competitors(raw):
    items = raw if isinstance(raw, list) else re.split(r"[,\n;]+", str(raw or ""))
    out = []
    for it in items:
        s = str(it or "").strip().lower()
        s = re.sub(r"^https?://(www\.)?instagram\.com/", "", s).strip("/@ ")
        s = s.split("/")[0].split("?")[0]
        if re.fullmatch(r"[a-z0-9._]{1,30}", s) and s not in out:
            out.append(s)
    return out[:30]


def merge_settings(cfg, incoming):
    out = json.loads(json.dumps(cfg))
    inc = incoming if isinstance(incoming, dict) else {}
    for k, v in (inc.get("meta") or {}).items():
        if isinstance(v, str) and v.startswith(MASK):
            continue
        out.setdefault("meta", {})[k] = str(v).strip()
    for k, v in (inc.get("tiktok") or {}).items():
        if isinstance(v, str) and v.startswith(MASK):
            continue
        val = str(v).strip()
        if k == "postMode" and val not in ("auto", "direct", "inbox"):
            continue
        out.setdefault("tiktok", {})[k] = val
    if "dailyLimit" in inc:
        try:
            out["dailyLimit"] = max(0, min(25, int(inc.get("dailyLimit"))))
        except (TypeError, ValueError):
            pass
    return out


# ---------- HTTP ----------
def http_json(method, url, params=None):
    params = {k: v for k, v in (params or {}).items() if v is not None}
    data = None
    if method == "GET":
        if params:
            url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    else:
        data = urllib.parse.urlencode(params).encode("utf-8")
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("User-Agent", "LuxviteVirtualHQ/1.1")
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        try:
            err = json.loads(e.read().decode("utf-8")).get("error") or {}
        except ValueError:
            err = {}
        raise GraphError(str(err.get("message") or f"HTTP {e.code}"), code=err.get("code") or e.code)
    except urllib.error.URLError as e:
        raise GraphError(f"Tidak bisa menghubungi Meta: {e.reason}")


def friendly(err):
    if isinstance(err, GraphError) and err.code == 190:
        return "Token kedaluwarsa/tidak valid, perlu sambung ulang di Pengaturan → Media Sosial."
    if isinstance(err, GraphError) and err.code in (10, 200, 3, 100) and "permission" in str(err).lower():
        return f"Izin app Meta kurang: {err}"
    return str(err)


def _g(method, path, params, base=GRAPH):
    return http_json(method, f"{base}/{path.lstrip('/')}", params)


# ---------- Sambungan ----------
PAGE_FIELDS = "id,name,access_token,instagram_business_account{id,username}"


def _pages_from_grants(app_id, app_secret, user_token):
    """Facebook Login for Business bisa memberi akses ke Page tetapi me/accounts tetap kosong.
    ID Page yang disetujui tercatat di token (granular_scopes), jadi Page dibaca langsung dari ID itu."""
    info = _g("GET", "debug_token", {"input_token": user_token, "access_token": f"{app_id}|{app_secret}"}).get("data") or {}
    ids = []
    for g in info.get("granular_scopes") or []:
        if str(g.get("scope") or "").startswith("pages_"):
            ids += [i for i in g.get("target_ids") or [] if i not in ids]
    pages = [_g("GET", str(i), {"fields": PAGE_FIELDS, "access_token": user_token}) for i in ids]
    return [p for p in pages if p.get("access_token")]


def meta_connect(app_id, app_secret, user_token):
    cfg = load_config()
    try:
        ll = _g("GET", "oauth/access_token", {"grant_type": "fb_exchange_token", "client_id": app_id, "client_secret": app_secret,
                                              "fb_exchange_token": user_token})
        long_user = ll.get("access_token") or user_token
        pages = _g("GET", "me/accounts", {"fields": PAGE_FIELDS, "access_token": long_user}).get("data") or []
        if not pages:
            pages = _pages_from_grants(app_id, app_secret, long_user)
    except GraphError as e:
        return {"ok": False, "error": friendly(e)}
    page = next((p for p in pages if p.get("instagram_business_account")), pages[0] if pages else None)
    if not page:
        return {"ok": False, "error": "Token tidak punya akses ke Page mana pun. Centang izin pages_show_list dan pilih Page Luxvite.id."}
    ig = page.get("instagram_business_account") or {}
    m = cfg.setdefault("meta", {})
    m.update({"appId": app_id, "appSecret": app_secret, "pageId": page.get("id"), "pageName": page.get("name"),
              "pageToken": page.get("access_token"), "pageTokenExpiresAt": 0, "igUserId": ig.get("id") or "", "igUsername": ig.get("username") or ""})
    _clear_health(cfg, "instagram", "facebook")
    save_config(cfg)
    return {"ok": True, "message": f"Tersambung ke Page {page.get('name')}" + (f" dan @{ig.get('username')}" if ig else " (Instagram belum tertaut ke Page)") + "."}


def oauth_dialog_url(app_id, redirect_uri, state, config_id=""):
    """Alamat dialog login Facebook. App bisnis memakai konfigurasi Facebook Login for Business (config_id),
    yang sudah memuat daftar izin; tanpa konfigurasi, izin diminta lewat scope."""
    params = {"client_id": app_id, "redirect_uri": redirect_uri, "state": state, "response_type": "code"}
    if config_id:
        params["config_id"] = config_id
    else:
        params["scope"] = ",".join(NEEDED_SCOPES)
    version = GRAPH.rsplit("/", 1)[-1]
    return f"https://www.facebook.com/{version}/dialog/oauth?" + urllib.parse.urlencode(params)


def oauth_exchange_code(app_id, app_secret, redirect_uri, code):
    """Kode dari dialog login → token pengguna. redirect_uri harus sama persis dengan yang dipakai di dialog."""
    d = _g("GET", "oauth/access_token", {"client_id": app_id, "client_secret": app_secret, "redirect_uri": redirect_uri, "code": code})
    tok = d.get("access_token")
    if not tok:
        raise GraphError("Meta tidak memberi token dari kode login.")
    return tok


def _threads_link(m, threads_secret, token):
    """Tukar token Threads pendek (Graph API Explorer, ±1 jam) menjadi 60 hari memakai Rahasia aplikasi Threads,
    yang berbeda dari rahasia app Meta. Token yang sudah jangka panjang ditolak penukaran, jadi diperpanjang lewat refresh.
    Token yang tidak bisa ditukar maupun diperpanjang tidak disimpan, supaya tidak mati diam-diam sejam kemudian."""
    try:
        th = _g("GET", "access_token", {"grant_type": "th_exchange_token", "client_secret": threads_secret, "access_token": token}, base=THREADS)
    except GraphError as exchange_err:
        try:
            th = _g("GET", "refresh_access_token", {"grant_type": "th_refresh_token", "access_token": token}, base=THREADS)
        except GraphError:
            _g("GET", "me", {"fields": "id", "access_token": token}, base=THREADS)  # token rusak → GraphError aslinya
            raise GraphError(f"penukaran token ditolak Meta ({exchange_err}). Periksa Threads App Secret (Pengaturan aplikasi → Dasar → "
                             "Rahasia aplikasi Threads), lalu buat token baru di Graph API Explorer.")
    tok, ttl = th.get("access_token") or token, int(th.get("expires_in") or 5184000)
    me = _g("GET", "me", {"fields": "id,username", "access_token": tok}, base=THREADS)
    m.update({"threadsToken": tok, "threadsUserId": me.get("id") or "", "threadsUsername": me.get("username") or "",
              "threadsTokenExpiresAt": time.time() + ttl, "threadsAppSecret": threads_secret})
    return me.get("username") or ""


def threads_connect(threads_secret, token):
    """Sambungkan Threads saja; sambungan Instagram/Facebook yang sudah ada tidak disentuh."""
    cfg = load_config()
    m = cfg.setdefault("meta", {})
    try:
        user = _threads_link(m, threads_secret, token)
    except GraphError as e:
        return {"ok": False, "error": f"Threads belum tersambung: {friendly(e)}"}
    _clear_health(cfg, "threads")
    save_config(cfg)
    return {"ok": True, "message": f"Threads tersambung ke @{user}." if user else "Threads tersambung."}


def threads_refresh_if_needed(cfg):
    m = cfg.get("meta") or {}
    exp = float(m.get("threadsTokenExpiresAt") or 0)
    if not m.get("threadsToken") or not exp or exp - time.time() > 10 * 86400:
        return False
    res = _g("GET", "refresh_access_token", {"grant_type": "th_refresh_token", "access_token": m["threadsToken"]}, base=THREADS)
    m["threadsToken"] = res.get("access_token") or m["threadsToken"]
    m["threadsTokenExpiresAt"] = time.time() + int(res.get("expires_in") or 5184000)
    save_config(cfg)
    return True


def meta_test():
    cfg = load_config()
    m = cfg.get("meta") or {}
    out = {}
    checks = {
        "instagram": (lambda: _g("GET", m["igUserId"], {"fields": "username,followers_count,media_count", "access_token": m["pageToken"]}),
                      lambda r: f"@{r.get('username')} · {r.get('followers_count', 0)} pengikut"),
        "facebook": (lambda: _g("GET", m["pageId"], {"fields": "name,followers_count", "access_token": m["pageToken"]}),
                     lambda r: f"{r.get('name')} · {r.get('followers_count', 0)} pengikut"),
        "threads": (lambda: _g("GET", "me", {"fields": "id,username", "access_token": m["threadsToken"]}, base=THREADS),
                    lambda r: f"@{r.get('username')}"),
        "tiktok": (lambda: _tiktok_test_probe(cfg), lambda r: r),
    }
    st = platform_status(cfg)
    for p, (call, fmt) in checks.items():
        if not st[p]["connected"]:
            out[p] = {"ok": False, "error": "Belum tersambung."}
            continue
        try:
            out[p] = {"ok": True, "account": fmt(call())}
        except GraphError as e:
            out[p] = {"ok": False, "error": friendly(e)}
    return out


# ---------- TikTok OAuth v2 & Content Posting API ----------
def tiktok_http_json(method, url, headers=None, form=None, json_body=None):
    hdrs = {"User-Agent": "LuxviteVirtualHQ/1.2"}
    if headers:
        hdrs.update(headers)
    data = None
    if form is not None:
        data = urllib.parse.urlencode({k: v for k, v in form.items() if v is not None}).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/x-www-form-urlencoded")
    elif json_body is not None:
        data = json.dumps(json_body, ensure_ascii=False).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json; charset=UTF-8")
    req = urllib.request.Request(url, data=data, method=method, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            payload = json.loads(resp.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        raw_err = e.read().decode("utf-8", "ignore")
        try:
            parsed = json.loads(raw_err)
        except ValueError:
            parsed = {}
        err_obj = parsed.get("error") if isinstance(parsed.get("error"), dict) else {}
        msg = (err_obj.get("message") or parsed.get("error_description") or parsed.get("message")
               or (parsed.get("error") if isinstance(parsed.get("error"), str) else "") or f"TikTok HTTP {e.code}")
        code = err_obj.get("code") or (parsed.get("error") if isinstance(parsed.get("error"), str) else e.code)
        raise GraphError(str(msg), code=code)
    except urllib.error.URLError as e:
        raise GraphError(f"Tidak bisa menghubungi TikTok: {e.reason}")
    if isinstance(payload.get("error"), str) and payload.get("error") not in ("", "ok"):
        raise GraphError(str(payload.get("error_description") or payload.get("error")), code=payload.get("error"))
    err_dict = payload.get("error") if isinstance(payload.get("error"), dict) else {}
    if err_dict and str(err_dict.get("code") or "ok").lower() not in ("ok", "0", "none", ""):
        raise GraphError(str(err_dict.get("message") or err_dict.get("code")), code=err_dict.get("code"))
    return payload


def tiktok_put_chunk(upload_url, chunk_bytes, start_byte, total_bytes, content_type="video/mp4"):
    end_byte = start_byte + len(chunk_bytes) - 1
    hdrs = {
        "User-Agent": "LuxviteVirtualHQ/1.2",
        "Content-Type": content_type,
        "Content-Length": str(len(chunk_bytes)),
        "Content-Range": f"bytes {start_byte}-{end_byte}/{total_bytes}",
    }
    req = urllib.request.Request(upload_url, data=chunk_bytes, method="PUT", headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=180) as resp:
            return resp.status
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "ignore")[:240]
        raise GraphError(f"Gagal mengunggah video ke TikTok (HTTP {e.code}): {detail}", code=e.code)
    except urllib.error.URLError as e:
        raise GraphError(f"Koneksi unggah video TikTok terputus: {e.reason}")


def tiktok_oauth_dialog_url(client_key, redirect_uri, state, scopes=TIKTOK_SCOPES):
    params = {
        "client_key": client_key,
        "scope": ",".join(scopes),
        "response_type": "code",
        "redirect_uri": redirect_uri,
        "state": state,
    }
    return TIKTOK_AUTH_URL + "?" + urllib.parse.urlencode(params)


def tiktok_oauth_exchange_code(client_key, client_secret, redirect_uri, code):
    res = tiktok_http_json("POST", f"{TIKTOK_API}/oauth/token/", form={
        "client_key": client_key,
        "client_secret": client_secret,
        "code": code,
        "grant_type": "authorization_code",
        "redirect_uri": redirect_uri,
    })
    data = res.get("data") if isinstance(res.get("data"), dict) and "access_token" in res.get("data", {}) else res
    if not data.get("access_token"):
        raise GraphError("TikTok tidak mengembalikan access_token dari kode login.")
    return data


def tiktok_user_info(access_token):
    hdr = {"Authorization": f"Bearer {access_token}"}
    try:
        res = tiktok_http_json("GET", f"{TIKTOK_API}/user/info/?fields=open_id,union_id,avatar_url,display_name,username", headers=hdr)
    except GraphError:
        res = tiktok_http_json("GET", f"{TIKTOK_API}/user/info/?fields=open_id,avatar_url,display_name", headers=hdr)
    return (res.get("data") or {}).get("user") or {}


def tiktok_creator_info(access_token):
    hdr = {"Authorization": f"Bearer {access_token}"}
    res = tiktok_http_json("POST", f"{TIKTOK_API}/post/publish/creator_info/query/", headers=hdr, json_body={})
    return res.get("data") or {}


def tiktok_get_creator_studio_meta():
    """Data wajib TikTok Direct Post UX Guidelines: identitas kreator live, opsi privasi aktif,
    status komentar/duet/stitch akun, dan batas durasi video."""
    cfg = load_config()
    if not platform_status(cfg)["tiktok"]["connected"]:
        return {"ok": False, "error": "Akun TikTok belum tersambung di Pengaturan → Media Sosial."}
    try:
        tiktok_refresh_if_needed(cfg)
        tt = cfg.get("tiktok") or {}
        tok = tt.get("accessToken") or ""
        user = tiktok_user_info(tok)
        creator = tiktok_creator_info(tok)
    except GraphError as e:
        return {"ok": False, "error": friendly(e)}
    uname = str(creator.get("creator_username") or user.get("username") or tt.get("username") or "").strip().lstrip("@")
    dname = str(creator.get("creator_nickname") or user.get("display_name") or tt.get("displayName") or uname or "TikTok Creator").strip()
    avatar = str(creator.get("creator_avatar_url") or user.get("avatar_url") or "").strip()
    priv_opts = list(creator.get("privacy_level_options") or ["SELF_ONLY"])
    return {
        "ok": True,
        "creator": {
            "username": uname,
            "nickname": dname,
            "avatarUrl": avatar,
            "privacyOptions": priv_opts,
            "commentDisabled": bool(creator.get("comment_disabled", False)),
            "duetDisabled": bool(creator.get("duet_disabled", False)),
            "stitchDisabled": bool(creator.get("stitch_disabled", False)),
            "maxVideoDurationSec": int(creator.get("max_video_post_duration_sec") or 600),
        },
    }


def tiktok_refresh_if_needed(cfg, force=False):
    tt = cfg.get("tiktok") or {}
    if not (tt.get("refreshToken") and tt.get("clientKey") and tt.get("clientSecret")):
        return False
    exp = float(tt.get("tokenExpiresAt") or 0)
    if not force and tt.get("accessToken") and exp and (exp - time.time() > 1800):
        return False
    res = tiktok_http_json("POST", f"{TIKTOK_API}/oauth/token/", form={
        "client_key": tt["clientKey"],
        "client_secret": tt["clientSecret"],
        "grant_type": "refresh_token",
        "refresh_token": tt["refreshToken"],
    })
    data = res.get("data") if isinstance(res.get("data"), dict) and "access_token" in res.get("data", {}) else res
    if not data.get("access_token"):
        raise GraphError("Gagal memperbarui token TikTok (refresh_token ditolak).")
    now = time.time()
    tt["accessToken"] = data["access_token"]
    if data.get("refresh_token"):
        tt["refreshToken"] = data["refresh_token"]
    tt["tokenExpiresAt"] = now + int(data.get("expires_in") or 86400)
    if data.get("refresh_expires_in"):
        tt["refreshExpiresAt"] = now + int(data.get("refresh_expires_in"))
    if data.get("scope"):
        tt["scope"] = str(data.get("scope"))
    if data.get("open_id"):
        tt["openId"] = str(data.get("open_id"))
    save_config(cfg)
    return True


def tiktok_connect_from_token_data(client_key, client_secret, token_data, post_mode="auto"):
    cfg = load_config()
    tt = cfg.setdefault("tiktok", {})
    tok = str(token_data.get("access_token") or "").strip()
    now = time.time()
    user = {}
    try:
        user = tiktok_user_info(tok)
    except GraphError:
        user = {}
    creator = {}
    try:
        creator = tiktok_creator_info(tok)
    except GraphError:
        creator = {}
    uname = str(user.get("username") or creator.get("creator_username") or tt.get("username") or "").strip().lstrip("@")
    dname = str(user.get("display_name") or creator.get("creator_nickname") or tt.get("displayName") or "").strip()
    mode = post_mode if post_mode in ("auto", "direct", "inbox") else (tt.get("postMode") or "auto")
    tt.update({
        "clientKey": client_key,
        "clientSecret": client_secret,
        "accessToken": tok,
        "refreshToken": str(token_data.get("refresh_token") or tt.get("refreshToken") or ""),
        "openId": str(token_data.get("open_id") or user.get("open_id") or tt.get("openId") or ""),
        "scope": str(token_data.get("scope") or tt.get("scope") or ",".join(TIKTOK_SCOPES)),
        "username": uname,
        "displayName": dname,
        "tokenExpiresAt": now + int(token_data.get("expires_in") or 86400),
        "refreshExpiresAt": now + int(token_data.get("refresh_expires_in") or 31536000),
        "postMode": mode,
    })
    _clear_health(cfg, "tiktok")
    save_config(cfg)
    label = f"@{uname}" if uname else (dname or "akun TikTok")
    return {"ok": True, "message": f"TikTok tersambung ke {label}."}


def _tiktok_test_probe(cfg):
    tiktok_refresh_if_needed(cfg)
    tt = cfg.get("tiktok") or {}
    tok = tt.get("accessToken") or ""
    user = tiktok_user_info(tok)
    creator = {}
    try:
        creator = tiktok_creator_info(tok)
    except GraphError:
        pass
    uname = user.get("username") or creator.get("creator_username") or tt.get("username") or ""
    dname = user.get("display_name") or creator.get("creator_nickname") or tt.get("displayName") or ""
    privs = creator.get("privacy_level_options") or []
    mode_note = "Direct Post Publik siap" if "PUBLIC_TO_EVERYONE" in privs else "Mode Sandbox (Inbox HP / Private)"
    acct = f"@{uname}" if uname else (dname or "TikTok")
    return f"{acct} · {mode_note}"


# ---------- Publikasi ----------
def _media_kind(item):
    fmt = str(item.get("format") or "").lower()
    if fmt in ("reel", "reels", "video") or item.get("video"):
        return "reel"
    slides = [s for s in item.get("slides") or [] if s]
    return "carousel" if len(slides) >= 2 else "image"


def can_publish(cfg, platform, item):
    if platform not in PLATFORMS:
        return False, f"Platform '{platform}' tidak dikenal. Pilih: {', '.join(PLATFORMS)}."
    if not platform_status(cfg)[platform]["connected"]:
        return False, f"{platform} belum tersambung di Pengaturan → Media Sosial."
    if platform != "tiktok" and not str(cfg.get("mediaPublicBaseUrl") or "").startswith("https://"):
        return False, ("Meta mengambil file dari URL publik media, dan HQ belum punya alamat publik "
                       "(aktif otomatis setelah HQ dipasang di homelab dengan HQ_PUBLIC_URL).")
    if str(item.get("status") or "") != "SIAP_POSTING":
        return False, "Konten belum berstatus Siap posting."
    if not str(item.get("qa") or "").upper().startswith("PASS"):
        return False, "Konten belum lulus pemeriksaan Senna."
    if platform == "tiktok" and _media_kind(item) != "reel" and not str(cfg.get("mediaPublicBaseUrl") or "").startswith("https://"):
        return False, "Carousel/foto TikTok diambil TikTok dari URL publik berdomain terverifikasi; alamat publik HQ belum diatur."
    if platform == "facebook" and _media_kind(item) == "reel":
        pass
    if platform == "threads" and _media_kind(item) == "reel":
        return False, "Reels belum didukung untuk Threads di versi ini."
    today = time.strftime("%Y-%m-%d")
    used = sum(1 for r in cfg.get("postLog") or [] if r.get("platform") == platform and str(r.get("date")) == today)
    if used >= int(cfg.get("dailyLimit") or DEFAULT_DAILY_LIMIT):
        return False, f"Sudah mencapai batas {cfg.get('dailyLimit')} posting hari ini di {platform}."
    return True, ""


PLATFORM_BLOCK_COOLDOWN_SEC = 6 * 3600
PLATFORM_PROBE_INTERVAL_SEC = 30 * 60


def mark_platform_health(platform, ok, error=""):
    """Catat platform yang sedang tidak bisa dipakai (mis. aplikasi Meta diblokir) agar penjadwal bisa mengalihkan konten."""
    cfg = load_config()
    h = cfg.setdefault("health", {})
    if ok:
        h[platform] = {"ok": True, "checkedAt": time.time()}
    else:
        h[platform] = {"ok": False, "blockedAt": time.time(), "checkedAt": time.time(), "error": str(error or "")[:240]}
    save_config(cfg)


def _clear_health(cfg, *platforms):
    """Akun yang baru berhasil disambung tidak boleh membawa tanda terblokir dari token lama."""
    for p in platforms:
        (cfg.get("health") or {}).pop(p, None)


def platform_blocked(cfg, platform):
    e = (cfg.get("health") or {}).get(platform) or {}
    return bool(e) and not e.get("ok", True) and time.time() - float(e.get("blockedAt") or 0) < PLATFORM_BLOCK_COOLDOWN_SEC


def error_means_platform_down(err):
    s = str(err or "").lower()
    return any(k in s for k in ("blocked", "kedaluwarsa", "sambung ulang", "belum tersambung", "token", "izin app", "permission"))


def probe_instagram_health(force=False):
    """Cek ringan akun Instagram (maks. tiap 30 menit). Gagal => ditandai diblokir sehingga Reels dialihkan ke TikTok."""
    cfg = load_config()
    if not platform_status(cfg)["instagram"]["connected"]:
        return False
    last = float(((cfg.get("health") or {}).get("instagram") or {}).get("checkedAt") or 0)
    if not force and time.time() - last < PLATFORM_PROBE_INTERVAL_SEC:
        return platform_blocked(cfg, "instagram")
    m = cfg.get("meta") or {}
    try:
        _g("GET", m["igUserId"], {"fields": "username", "access_token": m["pageToken"]})
    except GraphError as e:
        mark_platform_health("instagram", False, friendly(e))
        return True
    mark_platform_health("instagram", True)
    return False


def record_post(cfg, platform, res):
    cfg.setdefault("postLog", []).insert(0, {"platform": platform, "date": time.strftime("%Y-%m-%d"), "ts": time.time(),
                                             "id": res.get("id"), "permalink": res.get("permalink")})
    cfg["postLog"] = cfg["postLog"][:300]


def _url(base, rel):
    # base bisa berupa fungsi pembuat tautan (tautan bertanda tangan dari server) atau alamat dasar biasa.
    if callable(base):
        return base(str(rel).lstrip("/"))
    return base.rstrip("/") + "/" + str(rel).lstrip("/")


def _wait_container(cid, token, base=GRAPH, tries=40):
    for _ in range(tries):
        st = _g("GET", cid, {"fields": "status_code", "access_token": token}, base=base)
        code = str(st.get("status_code") or st.get("status") or "").upper()
        if code in ("FINISHED", "PUBLISHED"):
            return
        if code in ("ERROR", "EXPIRED"):
            raise GraphError(f"Meta gagal memproses media ({code}).")
        _sleep(5)
    raise GraphError("Meta terlalu lama memproses video.")


def _tiktok_can_direct_public(tt, can_public):
    """Mode Otomatis hanya posting langsung bila akunnya publik DAN audit Direct Post sudah disetujui TikTok
    (directPostAudited). Sebelum itu TikTok menolak posting langsung, jadi kontennya dikirim ke Inbox draf."""
    return bool(can_public and (tt or {}).get("directPostAudited"))


def _tiktok_publish_video(cfg, item, local_media_resolver=None):
    tiktok_refresh_if_needed(cfg)
    tt = cfg.get("tiktok") or {}
    tok = tt.get("accessToken") or ""
    if not tok:
        raise GraphError("Token TikTok kosong; sambungkan ulang TikTok di Pengaturan → Media Sosial.")
    rel_video = str(item.get("video") or "").strip()
    video_path = local_media_resolver(rel_video) if callable(local_media_resolver) else rel_video
    if not video_path or not os.path.isfile(video_path):
        raise GraphError(f"File video lokal TikTok tidak ditemukan: {rel_video}")
    video_size = os.path.getsize(video_path)
    if video_size <= 0:
        raise GraphError("File video MP4 kosong (0 byte).")

    max_single = 64 * 1024 * 1024
    if video_size <= max_single:
        chunk_size = video_size
        total_chunks = 1
    else:
        chunk_size = 16 * 1024 * 1024
        total_chunks = max(1, video_size // chunk_size)

    source_info = {
        "source": "FILE_UPLOAD",
        "video_size": video_size,
        "chunk_size": chunk_size,
        "total_chunk_count": total_chunks,
    }

    hdr = {"Authorization": f"Bearer {tok}"}
    creator = {}
    try:
        creator = tiktok_creator_info(tok)
    except GraphError:
        creator = {}
    priv_opts = creator.get("privacy_level_options") or []
    can_public = "PUBLIC_TO_EVERYONE" in priv_opts
    mode = str(tt.get("postMode") or "auto").lower()
    has_upload_scope = "video.upload" in str(tt.get("scope") or "video.upload")
    use_inbox = (mode == "inbox") or (mode == "auto" and has_upload_scope and not _tiktok_can_direct_public(tt, can_public))

    cap = str(item.get("caption") or item.get("title") or "").strip()[:2200]
    if use_inbox:
        init_res = tiktok_http_json("POST", f"{TIKTOK_API}/post/publish/inbox/video/init/", headers=hdr, json_body={
            "source_info": source_info,
        })
        delivery_mode = "inbox"
    else:
        privacy = "PUBLIC_TO_EVERYONE" if can_public else ("SELF_ONLY" if "SELF_ONLY" in priv_opts else (priv_opts[0] if priv_opts else "SELF_ONLY"))
        init_res = tiktok_http_json("POST", f"{TIKTOK_API}/post/publish/video/init/", headers=hdr, json_body={
            "post_info": {
                "title": cap,
                "privacy_level": privacy,
                "disable_duet": bool(creator.get("duet_disabled", False)),
                "disable_comment": bool(creator.get("comment_disabled", False)),
                "disable_stitch": bool(creator.get("stitch_disabled", False)),
            },
            "source_info": source_info,
        })
        delivery_mode = "direct_public" if privacy == "PUBLIC_TO_EVERYONE" else "direct_private"

    init_data = init_res.get("data") or {}
    publish_id = init_data.get("publish_id") or ""
    upload_url = init_data.get("upload_url") or ""
    if not (publish_id and upload_url):
        raise GraphError("TikTok tidak mengembalikan publish_id / upload_url.")

    with open(video_path, "rb") as vf:
        offset = 0
        for idx in range(total_chunks):
            read_len = (video_size - offset) if (idx == total_chunks - 1) else chunk_size
            buf = vf.read(read_len)
            tiktok_put_chunk(upload_url, buf, offset, video_size, content_type="video/mp4")
            offset += len(buf)

    post_ids = []
    for _ in range(30):
        st_res = tiktok_http_json("POST", f"{TIKTOK_API}/post/publish/status/fetch/", headers=hdr, json_body={"publish_id": publish_id})
        st_data = st_res.get("data") or {}
        status_code = str(st_data.get("status") or "").upper()
        if status_code in ("PUBLISH_COMPLETE", "SEND_TO_USER_INBOX"):
            post_ids = st_data.get("publicaly_available_post_id") or []
            break
        if status_code == "FAILED":
            reason = st_data.get("fail_reason") or "ditolak TikTok"
            raise GraphError(f"TikTok gagal memproses video ({reason}).")
        _sleep(3)

    uname = str(tt.get("username") or creator.get("creator_username") or "").strip().lstrip("@")
    if post_ids and uname:
        link = f"https://www.tiktok.com/@{uname}/video/{post_ids[0]}"
    elif uname:
        link = f"https://www.tiktok.com/@{uname}"
    else:
        link = "https://www.tiktok.com/"
    return {"ok": True, "id": str(post_ids[0] if post_ids else publish_id), "permalink": link, "delivery": delivery_mode}


def tiktok_composer_publish(video_path, options):
    """Publikasi langsung dari UI TikTok Direct Post Studio yang memenuhi seluruh pedoman UX Audit TikTok:
    - Pilihan privasi wajib dipilih manual oleh pengguna (tanpa default)
    - Toggle Comment / Duet / Stitch default nonaktif
    - Pengungkapan Konten Komersial (Your Brand / Branded Content) & larangan SELF_ONLY untuk Branded Content
    - Mendukung Direct Post (video.publish) maupun Send Draft to Inbox (video.upload)."""
    cfg = load_config()
    if not platform_status(cfg)["tiktok"]["connected"]:
        return {"ok": False, "error": "Akun TikTok belum tersambung."}
    opts = options if isinstance(options, dict) else {}
    delivery = str(opts.get("deliveryMode") or "direct").strip().lower()
    caption = str(opts.get("title") or "").strip()[:2200]
    privacy = str(opts.get("privacyLevel") or "").strip()
    allow_comment = bool(opts.get("allowComment", False))
    allow_duet = bool(opts.get("allowDuet", False))
    allow_stitch = bool(opts.get("allowStitch", False))
    disclose = bool(opts.get("discloseCommercial", False))
    your_brand = bool(opts.get("yourBrand", False))
    branded_content = bool(opts.get("brandedContent", False))

    if not video_path or not os.path.isfile(video_path):
        return {"ok": False, "error": "File video MP4 yang dipilih tidak ditemukan."}
    video_size = os.path.getsize(video_path)
    if video_size <= 0:
        return {"ok": False, "error": "File video MP4 kosong."}

    if delivery == "direct":
        if not privacy:
            return {"ok": False, "error": "Pilih pengaturan privasi video terlebih dahulu (wajib dipilih manual)."}
        if disclose and not (your_brand or branded_content):
            return {"ok": False, "error": "Pilih jenis pengungkapan konten komersial (Your Brand, Branded Content, atau keduanya)."}
        if disclose and branded_content and privacy == "SELF_ONLY":
            return {"ok": False, "error": "Konten bermerek (Branded Content) tidak boleh disetel ke visibilitas Privat (Only Me)."}

    try:
        tiktok_refresh_if_needed(cfg)
        tt = cfg.get("tiktok") or {}
        tok = tt.get("accessToken") or ""
        hdr = {"Authorization": f"Bearer {tok}"}
        creator = tiktok_creator_info(tok)
        priv_opts = creator.get("privacy_level_options") or ["SELF_ONLY"]
        max_single = 64 * 1024 * 1024
        chunk_size = video_size if video_size <= max_single else (16 * 1024 * 1024)
        total_chunks = 1 if video_size <= max_single else max(1, video_size // chunk_size)
        source_info = {
            "source": "FILE_UPLOAD",
            "video_size": video_size,
            "chunk_size": chunk_size,
            "total_chunk_count": total_chunks,
        }
        if delivery == "inbox":
            init_res = tiktok_http_json("POST", f"{TIKTOK_API}/post/publish/inbox/video/init/", headers=hdr, json_body={
                "source_info": source_info,
            })
            delivery_mode = "inbox"
        else:
            if privacy not in priv_opts:
                return {"ok": False, "error": f"Level privasi '{privacy}' belum diizinkan oleh status akun/aplikasi TikTok saat ini ({', '.join(priv_opts)})."}
            post_info = {
                "title": caption,
                "privacy_level": privacy,
                "disable_comment": True if creator.get("comment_disabled") else (not allow_comment),
                "disable_duet": True if creator.get("duet_disabled") else (not allow_duet),
                "disable_stitch": True if creator.get("stitch_disabled") else (not allow_stitch),
                "brand_content_toggle": bool(disclose and branded_content),
                "brand_organic_toggle": bool(disclose and your_brand),
            }
            init_res = tiktok_http_json("POST", f"{TIKTOK_API}/post/publish/video/init/", headers=hdr, json_body={
                "post_info": post_info,
                "source_info": source_info,
            })
            delivery_mode = "direct_public" if privacy == "PUBLIC_TO_EVERYONE" else "direct_private"

        init_data = init_res.get("data") or {}
        publish_id = init_data.get("publish_id") or ""
        upload_url = init_data.get("upload_url") or ""
        if not (publish_id and upload_url):
            return {"ok": False, "error": "TikTok tidak mengembalikan publish_id / upload_url."}

        with open(video_path, "rb") as vf:
            offset = 0
            for idx in range(total_chunks):
                read_len = (video_size - offset) if (idx == total_chunks - 1) else chunk_size
                buf = vf.read(read_len)
                tiktok_put_chunk(upload_url, buf, offset, video_size, content_type="video/mp4")
                offset += len(buf)

        post_ids = []
        final_status = "PROCESSING_UPLOAD"
        for _ in range(30):
            st_res = tiktok_http_json("POST", f"{TIKTOK_API}/post/publish/status/fetch/", headers=hdr, json_body={"publish_id": publish_id})
            st_data = st_res.get("data") or {}
            final_status = str(st_data.get("status") or "").upper()
            if final_status in ("PUBLISH_COMPLETE", "SEND_TO_USER_INBOX"):
                post_ids = st_data.get("publicaly_available_post_id") or []
                break
            if final_status == "FAILED":
                reason = st_data.get("fail_reason") or "ditolak TikTok"
                return {"ok": False, "error": f"TikTok gagal memproses video ({reason})."}
            _sleep(3)

        uname = str(tt.get("username") or creator.get("creator_username") or "").strip().lstrip("@")
        link = f"https://www.tiktok.com/@{uname}/video/{post_ids[0]}" if (post_ids and uname) else (f"https://www.tiktok.com/@{uname}" if uname else "https://www.tiktok.com/")
        res_out = {"ok": True, "id": str(post_ids[0] if post_ids else publish_id), "publishId": publish_id, "status": final_status, "permalink": link, "delivery": delivery_mode}
        record_post(cfg, "tiktok", res_out)
        save_config(cfg)
        return res_out
    except GraphError as e:
        return {"ok": False, "error": friendly(e)}


def _tiktok_photo_jpeg(abs_png):
    """TikTok Photo Mode hanya menerima JPEG/WEBP. Buat salinan .tiktok.jpg di samping slide (sekali saja)."""
    base, ext = os.path.splitext(abs_png)
    if ext.lower() in (".jpg", ".jpeg", ".webp"):
        return abs_png
    out = base + ".tiktok.jpg"
    if os.path.isfile(out) and os.path.getsize(out) > 0:
        return out
    ff = shutil.which("ffmpeg")
    if ff:
        r = subprocess.run([ff, "-y", "-loglevel", "error", "-i", abs_png, "-q:v", "2", out], capture_output=True, timeout=60)
        if r.returncode == 0 and os.path.isfile(out):
            return out
    try:
        from PIL import Image
        Image.open(abs_png).convert("RGB").save(out, "JPEG", quality=92)
        return out
    except Exception as e:
        raise GraphError(f"Gagal mengubah slide ke JPEG untuk TikTok: {e}")


def _tiktok_publish_photos(cfg, item, media_base, local_media_resolver):
    tiktok_refresh_if_needed(cfg)
    tt = cfg.get("tiktok") or {}
    tok = tt.get("accessToken") or ""
    if not tok:
        raise GraphError("Token TikTok kosong; sambungkan ulang TikTok di Pengaturan → Media Sosial.")
    slides = [s for s in item.get("slides") or [] if s][:35]
    if not slides:
        raise GraphError("Konten tidak punya slide untuk dikirim ke TikTok.")
    urls = []
    for rel in slides:
        abs_p = local_media_resolver(rel) if callable(local_media_resolver) else ""
        if not abs_p or not os.path.isfile(abs_p):
            raise GraphError(f"Slide tidak ditemukan: {rel}")
        jpg = _tiktok_photo_jpeg(abs_p)
        rel_jpg = os.path.relpath(jpg, os.path.dirname(os.path.dirname(abs_p)))
        rel_jpg = str(rel).rsplit("/", 1)[0] + "/" + os.path.basename(jpg)
        urls.append(_url(media_base, rel_jpg))
    hdr = {"Authorization": f"Bearer {tok}"}
    creator = {}
    try:
        creator = tiktok_creator_info(tok)
    except GraphError:
        creator = {}
    priv_opts = creator.get("privacy_level_options") or []
    can_public = "PUBLIC_TO_EVERYONE" in priv_opts
    mode = str(tt.get("postMode") or "auto").lower()
    has_upload_scope = "video.upload" in str(tt.get("scope") or "video.upload")
    use_inbox = (mode == "inbox") or (mode == "auto" and has_upload_scope and not _tiktok_can_direct_public(tt, can_public))
    cap = str(item.get("caption") or item.get("title") or "").strip()
    title = str(item.get("title") or cap)[:90]
    body = {"media_type": "PHOTO",
            "source_info": {"source": "PULL_FROM_URL", "photo_cover_index": 0, "photo_images": urls}}
    if use_inbox:
        body["post_mode"] = "MEDIA_UPLOAD"
        body["post_info"] = {"title": title, "description": cap[:4000]}
        delivery = "inbox"
    else:
        privacy = "PUBLIC_TO_EVERYONE" if can_public else ("SELF_ONLY" if "SELF_ONLY" in priv_opts else (priv_opts[0] if priv_opts else "SELF_ONLY"))
        body["post_mode"] = "DIRECT_POST"
        body["post_info"] = {"title": title, "description": cap[:4000], "privacy_level": privacy,
                             "disable_comment": bool(creator.get("comment_disabled", False)), "auto_add_music": True}
        delivery = "direct_public" if privacy == "PUBLIC_TO_EVERYONE" else "direct_private"
    init = tiktok_http_json("POST", f"{TIKTOK_API}/post/publish/content/init/", headers=hdr, json_body=body)
    publish_id = (init.get("data") or {}).get("publish_id") or ""
    if not publish_id:
        raise GraphError("TikTok tidak mengembalikan publish_id untuk carousel.")
    post_ids = []
    for _ in range(30):
        st = (tiktok_http_json("POST", f"{TIKTOK_API}/post/publish/status/fetch/", headers=hdr, json_body={"publish_id": publish_id}).get("data") or {})
        code = str(st.get("status") or "").upper()
        if code in ("PUBLISH_COMPLETE", "SEND_TO_USER_INBOX"):
            post_ids = st.get("publicaly_available_post_id") or []
            break
        if code == "FAILED":
            raise GraphError(f"TikTok gagal memproses carousel ({st.get('fail_reason') or 'ditolak TikTok'}).")
        _sleep(3)
    uname = str(tt.get("username") or creator.get("creator_username") or "").strip().lstrip("@")
    link = f"https://www.tiktok.com/@{uname}/photo/{post_ids[0]}" if (post_ids and uname) else (f"https://www.tiktok.com/@{uname}" if uname else "https://www.tiktok.com/")
    return {"ok": True, "id": str(post_ids[0] if post_ids else publish_id), "permalink": link, "delivery": delivery}


def publish(item, platform, media_base, local_media_resolver=None):
    cfg = load_config()
    if platform == "tiktok":
        if _media_kind(item) != "reel":
            return _tiktok_publish_photos(cfg, item, media_base, local_media_resolver)
        return _tiktok_publish_video(cfg, item, local_media_resolver=local_media_resolver)
    m = cfg.get("meta") or {}
    kind = _media_kind(item)
    cap = str(item.get("caption") or "")
    slides = [s for s in item.get("slides") or [] if s]
    if platform == "instagram":
        ig, tok = m["igUserId"], m["pageToken"]
        if kind == "carousel":
            kids = [_g("POST", f"{ig}/media", {"image_url": _url(media_base, s), "is_carousel_item": "true", "access_token": tok})["id"]
                    for s in slides[:10]]
            cid = _g("POST", f"{ig}/media", {"media_type": "CAROUSEL", "children": ",".join(kids), "caption": cap, "access_token": tok})["id"]
        elif kind == "reel":
            cid = _g("POST", f"{ig}/media", {"media_type": "REELS", "video_url": _url(media_base, item.get("video")), "caption": cap,
                                             "access_token": tok})["id"]
            _wait_container(cid, tok)
        else:
            cid = _g("POST", f"{ig}/media", {"image_url": _url(media_base, slides[0]), "caption": cap, "access_token": tok})["id"]
        mid = _g("POST", f"{ig}/media_publish", {"creation_id": cid, "access_token": tok})["id"]
        link = _g("GET", mid, {"fields": "permalink", "access_token": tok}).get("permalink") or ""
        return {"ok": True, "id": mid, "permalink": link}
    if platform == "facebook":
        pid, tok = m["pageId"], m["pageToken"]
        if kind == "reel":
            res = _g("POST", f"{pid}/videos", {"file_url": _url(media_base, item.get("video")), "description": cap, "access_token": tok})
            mid = res.get("id")
        elif kind == "carousel":
            ids = [_g("POST", f"{pid}/photos", {"url": _url(media_base, s), "published": "false", "access_token": tok})["id"] for s in slides[:10]]
            params = {"message": cap, "access_token": tok}
            for i, fid in enumerate(ids):
                params[f"attached_media[{i}]"] = json.dumps({"media_fbid": fid})
            mid = _g("POST", f"{pid}/feed", params)["id"]
        else:
            res = _g("POST", f"{pid}/photos", {"url": _url(media_base, slides[0]), "caption": cap, "access_token": tok})
            mid = res.get("post_id") or res.get("id")
        link = _g("GET", mid, {"fields": "permalink_url", "access_token": tok}).get("permalink_url") or ""
        return {"ok": True, "id": mid, "permalink": link}
    if platform == "threads":
        uid, tok = m["threadsUserId"], m["threadsToken"]
        text = cap[:500]
        if kind == "carousel":
            kids = [_g("POST", f"{uid}/threads", {"media_type": "IMAGE", "image_url": _url(media_base, s), "is_carousel_item": "true",
                                                 "access_token": tok}, base=THREADS)["id"] for s in slides[:20]]
            cid = _g("POST", f"{uid}/threads", {"media_type": "CAROUSEL", "children": ",".join(kids), "text": text, "access_token": tok}, base=THREADS)["id"]
        elif slides:
            cid = _g("POST", f"{uid}/threads", {"media_type": "IMAGE", "image_url": _url(media_base, slides[0]), "text": text,
                                               "access_token": tok}, base=THREADS)["id"]
        else:
            cid = _g("POST", f"{uid}/threads", {"media_type": "TEXT", "text": text, "access_token": tok}, base=THREADS)["id"]
        mid = _g("POST", f"{uid}/threads_publish", {"creation_id": cid, "access_token": tok}, base=THREADS)["id"]
        link = _g("GET", mid, {"fields": "permalink", "access_token": tok}, base=THREADS).get("permalink") or ""
        return {"ok": True, "id": mid, "permalink": link}
    raise GraphError(f"Platform '{platform}' tidak dikenal.")


# ---------- Statistik & riset ----------
def _metrics(mid, tok, media_type):
    names = "reach,likes,comments,saved,shares" + (",views" if str(media_type).upper() in ("VIDEO", "REELS") else "")
    try:
        data = _g("GET", f"{mid}/insights", {"metric": names, "access_token": tok}).get("data") or []
    except GraphError:
        return {}
    out = {}
    for d in data:
        vals = d.get("values") or [{}]
        out[d.get("name")] = vals[0].get("value", d.get("total_value", {}).get("value") if isinstance(d.get("total_value"), dict) else 0)
    return out


def ig_profile():
    m = load_config().get("meta") or {}
    return _g("GET", m["igUserId"], {"fields": "username,followers_count,media_count", "access_token": m["pageToken"]})


def _metric_totals(data):
    """Jumlah tiap metrik yang benar-benar dikembalikan Meta; metrik tanpa data tidak dicatat (bukan nol)."""
    out = {}
    for d in data or []:
        total = d.get("total_value")
        vals = [total.get("value")] if isinstance(total, dict) else [v.get("value") for v in d.get("values") or []]
        nums = [v for v in vals if isinstance(v, (int, float))]
        if nums:
            out[d.get("name")] = sum(nums)
    return out


def _stat(path, params, base=GRAPH):
    try:
        return _metric_totals(_g("GET", path, params, base=base).get("data"))
    except GraphError:
        return {}


def page_insights(days=7):
    m = load_config().get("meta") or {}
    pid, tok = m["pageId"], m["pageToken"]
    out = {"followers": int(_g("GET", pid, {"fields": "followers_count", "access_token": tok}).get("followers_count") or 0)}
    now = int(time.time())
    out.update(_stat(f"{pid}/insights", {"metric": "page_media_view,page_post_engagements", "period": "day",
                                         "since": now - days * 86400, "until": now, "access_token": tok}))
    return out


def threads_insights(days=7):
    m = load_config().get("meta") or {}
    path, tok = f"{m['threadsUserId']}/threads_insights", m["threadsToken"]
    now = int(time.time())
    out = _stat(path, {"metric": "views,likes,replies,reposts,quotes", "since": now - days * 86400, "until": now, "access_token": tok}, THREADS)
    # followers_count tidak menerima since/until, jadi ditanyakan terpisah.
    out.update(_stat(path, {"metric": "followers_count", "access_token": tok}, THREADS))
    return out


def ig_insights(limit=25):
    m = load_config().get("meta") or {}
    ig, tok = m["igUserId"], m["pageToken"]
    media = _g("GET", f"{ig}/media", {"fields": "id,caption,media_type,timestamp,permalink,like_count,comments_count",
                                      "limit": max(1, min(50, int(limit))), "access_token": tok}).get("data") or []
    out = []
    for p in media:
        met = _metrics(p["id"], tok, p.get("media_type"))
        out.append({**p, "caption": str(p.get("caption") or "")[:200], "reach": met.get("reach"), "saved": met.get("saved"),
                    "shares": met.get("shares"), "views": met.get("views")})
    return out


def ig_competitor(username):
    m = load_config().get("meta") or {}
    u = normalize_competitors([username])
    if not u:
        raise GraphError("Username kompetitor tidak valid.")
    fields = (f"business_discovery.username({u[0]}){{username,name,followers_count,media_count,"
              "media.limit(12){caption,like_count,comments_count,timestamp,media_type,media_url,thumbnail_url,permalink}}")
    bd = _g("GET", m["igUserId"], {"fields": fields, "access_token": m["pageToken"]}).get("business_discovery") or {}
    media = (bd.get("media") or {}).get("data") or []
    for p in media:
        p["caption"] = str(p.get("caption") or "")[:200]
    bd["media"] = media
    return bd


def ig_hashtag(tag, kind="top"):
    cfg = load_config()
    m = cfg.get("meta") or {}
    t = re.sub(r"[^0-9a-zA-Z_]", "", str(tag or "").lstrip("#")).lower()
    if not t:
        raise GraphError("Hashtag tidak valid.")
    now = time.time()
    log = [r for r in cfg.get("hashtagLog") or [] if now - float(r.get("ts") or 0) < 7 * 86400]
    seen = {r.get("tag") for r in log}
    if t not in seen and len(seen) >= HASHTAG_WEEKLY_MAX:
        raise GraphError(f"Kuota {HASHTAG_WEEKLY_MAX} hashtag per 7 hari sudah habis; pakai hashtag yang sudah dicari minggu ini.")
    hid = (_g("GET", "ig_hashtag_search", {"user_id": m["igUserId"], "q": t, "access_token": m["pageToken"]}).get("data") or [{}])[0].get("id")
    if not hid:
        return []
    if t not in seen:
        log.append({"tag": t, "ts": now})
    cfg["hashtagLog"] = log
    save_config(cfg)
    edge = "recent_media" if kind == "recent" else "top_media"
    data = _g("GET", f"{hid}/{edge}", {"user_id": m["igUserId"], "fields": "caption,like_count,comments_count,media_type,media_url,permalink,timestamp",
                                      "limit": 25, "access_token": m["pageToken"]}).get("data") or []
    for p in data:
        p["caption"] = str(p.get("caption") or "")[:200]
    return data


def ig_comments(limit=10):
    m = load_config().get("meta") or {}
    ig, tok = m["igUserId"], m["pageToken"]
    media = _g("GET", f"{ig}/media", {"fields": "id,caption,permalink", "limit": max(1, min(25, int(limit))), "access_token": tok}).get("data") or []
    out = []
    for p in media:
        cs = _g("GET", f"{p['id']}/comments", {"fields": "text,username,timestamp,like_count", "limit": 20, "access_token": tok}).get("data") or []
        for c in cs:
            out.append({"post": p.get("permalink"), "user": c.get("username"), "text": str(c.get("text") or "")[:300], "timestamp": c.get("timestamp")})
    try:
        tags = _g("GET", f"{ig}/tags", {"fields": "caption,username,permalink,timestamp", "limit": 10, "access_token": tok}).get("data") or []
    except GraphError:
        tags = []
    for t in tags:
        out.append({"post": t.get("permalink"), "user": t.get("username"), "text": f"[mention] {str(t.get('caption') or '')[:300]}", "timestamp": t.get("timestamp")})
    return out


def engagement_rate(post, followers):
    inter = sum(int(post.get(k) or 0) for k in ("like_count", "comments_count", "saved", "shares"))
    base = post.get("reach") or followers or 0
    return round(inter / base, 4) if base else 0.0


# ---------- Pesan langsung (DM) Instagram & Facebook Page ----------
# Butuh izin token instagram_manage_messages (Instagram) dan pages_messaging (Facebook). Meta hanya mengizinkan balasan
# dalam 24 jam sejak pesan terakhir pelanggan (messaging_type RESPONSE).
DM_PLATFORMS = ("instagram", "messenger")
DM_TEXT_MAX = 1000


def dm_conversations(platform, limit=15):
    """Percakapan terbaru beserta 5 pesan terakhirnya (terbaru dulu). platform: instagram | messenger."""
    m = load_config().get("meta") or {}
    rows = _g("GET", f"{m['pageId']}/conversations", {
        "platform": platform, "limit": max(1, min(25, int(limit))), "access_token": m["pageToken"],
        "fields": "id,updated_time,messages.limit(5){id,message,created_time,from}",
    }).get("data") or []
    return [{"id": c.get("id"), "platform": platform, "messages": (c.get("messages") or {}).get("data") or []} for c in rows]


def dm_send(platform, recipient_id, text):
    m = load_config().get("meta") or {}
    return _g("POST", f"{m['pageId']}/messages", {
        "recipient": json.dumps({"id": str(recipient_id)}), "message": json.dumps({"text": str(text)[:DM_TEXT_MAX]}),
        "messaging_type": "RESPONSE", "access_token": m["pageToken"],
    })


def verify_webhook_signature(raw_body, header):
    """Kiriman webhook Meta ditandatangani dengan App Secret; tanpa tanda tangan yang cocok, ditolak."""
    secret = str((load_config().get("meta") or {}).get("appSecret") or "")
    header = str(header or "")
    if not secret or not header.startswith("sha256="):
        return False
    want = hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(want.encode(), header[7:].encode("utf-8", "replace"))


def webhook_has_customer_message(payload):
    """True bila kiriman memuat pesan dari pelanggan (bukan gema balasan kita, tanda dibaca, atau terkirim)."""
    if not isinstance(payload, dict) or payload.get("object") not in ("page", "instagram"):
        return False
    for entry in payload.get("entry") or []:
        if not isinstance(entry, dict):
            continue
        if any(isinstance(c, dict) and c.get("field") == "messages" for c in entry.get("changes") or []):
            return True
        for event in entry.get("messaging") or []:
            msg = event.get("message") if isinstance(event, dict) else None
            if isinstance(msg, dict) and not msg.get("is_echo"):
                return True
    return False


def register_dm_webhook(callback_url, verify_token):
    """Daftarkan alamat webhook di app Meta dan langgankan Page ke pesan masuk. Page butuh izin pages_manage_metadata."""
    m = load_config().get("meta") or {}
    if not all(m.get(k) for k in ("appId", "appSecret", "pageId", "pageToken")):
        return {"ok": False, "steps": ["Meta belum tersambung di Pengaturan."]}
    app_token = f"{m['appId']}|{m['appSecret']}"
    calls = [(f"app: {obj}", f"{m['appId']}/subscriptions", {"object": obj, "callback_url": callback_url, "verify_token": verify_token,
                                                           "fields": "messages", "access_token": app_token}) for obj in ("page", "instagram")]
    calls.append(("Page Luxvite", f"{m['pageId']}/subscribed_apps", {"subscribed_fields": "messages", "access_token": m["pageToken"]}))
    steps, ok = [], True
    for label, path, params in calls:
        try:
            _g("POST", path, params)
            steps.append(f"{label}: berhasil")
        except Exception as e:
            ok = False
            steps.append(f"{label}: GAGAL ({str(e).replace(m['appSecret'], '***')[:200]})")
    return {"ok": ok, "steps": steps}


def ig_user_profile(igsid):
    """Profil pengirim DM Instagram, termasuk apakah ia mengikuti akun bisnis kita (butuh instagram_manage_messages)."""
    m = load_config().get("meta") or {}
    return _g("GET", str(igsid), {"fields": "username,name,is_user_follow_business", "access_token": m["pageToken"]})


NEEDED_SCOPES = ("pages_show_list", "pages_read_engagement", "pages_manage_posts", "instagram_basic", "instagram_content_publish",
                 "instagram_manage_insights", "instagram_manage_comments", "instagram_manage_messages", "pages_messaging", "pages_manage_metadata", "read_insights")


def token_missing_scopes():
    """Izin yang dibutuhkan HQ tetapi tidak ada di token Page tersimpan (dibaca dari debug_token Meta)."""
    m = load_config().get("meta") or {}
    d = _g("GET", "debug_token", {"input_token": m.get("pageToken"), "access_token": f"{m.get('appId')}|{m.get('appSecret')}"}).get("data") or {}
    have = set(d.get("scopes") or [])
    return [s for s in NEEDED_SCOPES if s not in have]
