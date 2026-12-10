"""Koneksi Media Sosial HQ: penyimpanan konfigurasi (rahasia tidak pernah dikirim mentah ke browser) dan klien Meta Graph API
(Instagram lewat Facebook Login, Facebook Page, Threads). HTTP lewat `http_json` yang bisa diganti di tes."""
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

GRAPH = "https://graph.facebook.com/v25.0"
THREADS = "https://graph.threads.net/v1.0"
PLATFORMS = ("instagram", "facebook", "threads")
HASHTAG_WEEKLY_MAX = 30
DEFAULT_DAILY_LIMIT = 3
SECRET_KEYS = ("appSecret", "pageToken", "threadsToken", "userToken", "threadsAppSecret")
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
    return {"meta": {}, "dailyLimit": DEFAULT_DAILY_LIMIT,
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
    return {
        "instagram": {"connected": bool(m.get("igUserId") and m.get("pageToken")),
                      "account": f"@{m['igUsername']}" if m.get("igUsername") else "", "expiresAt": m.get("pageTokenExpiresAt") or 0},
        "facebook": {"connected": bool(m.get("pageId") and m.get("pageToken")), "account": m.get("pageName") or "",
                     "expiresAt": m.get("pageTokenExpiresAt") or 0},
        "threads": {"connected": bool(m.get("threadsUserId") and m.get("threadsToken")),
                    "account": f"@{m['threadsUsername']}" if m.get("threadsUsername") else "", "expiresAt": m.get("threadsTokenExpiresAt") or 0},
    }


def mask_config(cfg):
    meta = dict(cfg.get("meta") or {})
    for k in SECRET_KEYS:
        if k in meta:
            meta[k] = _mask(meta[k])
    today = time.strftime("%Y-%m-%d")
    used = {p: sum(1 for r in cfg.get("postLog") or [] if r.get("platform") == p and str(r.get("date")) == today) for p in PLATFORMS}
    week_tags = {r.get("tag") for r in cfg.get("hashtagLog") or [] if time.time() - float(r.get("ts") or 0) < 7 * 86400}
    return {"meta": meta, "platforms": platform_status(cfg),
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
def meta_connect(app_id, app_secret, user_token):
    cfg = load_config()
    try:
        ll = _g("GET", "oauth/access_token", {"grant_type": "fb_exchange_token", "client_id": app_id, "client_secret": app_secret,
                                              "fb_exchange_token": user_token})
        long_user = ll.get("access_token") or user_token
        pages = _g("GET", "me/accounts", {"fields": "id,name,access_token,instagram_business_account{id,username}",
                                          "access_token": long_user}).get("data") or []
    except GraphError as e:
        return {"ok": False, "error": friendly(e)}
    page = next((p for p in pages if p.get("instagram_business_account")), pages[0] if pages else None)
    if not page:
        return {"ok": False, "error": "Token tidak punya akses ke Page mana pun. Centang izin pages_show_list dan pilih Page Luxvite.id."}
    ig = page.get("instagram_business_account") or {}
    m = cfg.setdefault("meta", {})
    m.update({"appId": app_id, "appSecret": app_secret, "pageId": page.get("id"), "pageName": page.get("name"),
              "pageToken": page.get("access_token"), "pageTokenExpiresAt": 0, "igUserId": ig.get("id") or "", "igUsername": ig.get("username") or ""})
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
    if not str(cfg.get("mediaPublicBaseUrl") or "").startswith("https://"):
        return False, ("Meta mengambil file dari URL publik media, dan HQ belum punya alamat publik "
                       "(aktif otomatis setelah HQ dipasang di homelab dengan HQ_PUBLIC_URL).")
    if str(item.get("status") or "") != "SIAP_POSTING":
        return False, "Konten belum berstatus Siap posting."
    if not str(item.get("qa") or "").upper().startswith("PASS"):
        return False, "Konten belum lulus pemeriksaan Senna."
    if platform == "facebook" and _media_kind(item) == "reel":
        pass
    if platform == "threads" and _media_kind(item) == "reel":
        return False, "Reels belum didukung untuk Threads di versi ini."
    today = time.strftime("%Y-%m-%d")
    used = sum(1 for r in cfg.get("postLog") or [] if r.get("platform") == platform and str(r.get("date")) == today)
    if used >= int(cfg.get("dailyLimit") or DEFAULT_DAILY_LIMIT):
        return False, f"Sudah mencapai batas {cfg.get('dailyLimit')} posting hari ini di {platform}."
    return True, ""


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


def publish(item, platform, media_base):
    cfg = load_config()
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


def ig_user_profile(igsid):
    """Profil pengirim DM Instagram, termasuk apakah ia mengikuti akun bisnis kita (butuh instagram_manage_messages)."""
    m = load_config().get("meta") or {}
    return _g("GET", str(igsid), {"fields": "username,name,is_user_follow_business", "access_token": m["pageToken"]})


NEEDED_SCOPES = ("pages_show_list", "pages_read_engagement", "pages_manage_posts", "instagram_basic", "instagram_content_publish",
                 "instagram_manage_insights", "instagram_manage_comments", "instagram_manage_messages", "pages_messaging")


def token_missing_scopes():
    """Izin yang dibutuhkan HQ tetapi tidak ada di token Page tersimpan (dibaca dari debug_token Meta)."""
    m = load_config().get("meta") or {}
    d = _g("GET", "debug_token", {"input_token": m.get("pageToken"), "access_token": f"{m.get('appId')}|{m.get('appSecret')}"}).get("data") or {}
    have = set(d.get("scopes") or [])
    return [s for s in NEEDED_SCOPES if s not in have]
