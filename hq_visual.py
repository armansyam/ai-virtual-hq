"""Aturan konten visual Luxvite: bentuk slide & Reels yang boleh dirender, diturunkan dari konten acuan yang sudah disetujui CEO.
Modul murni (tanpa I/O). Perenderan: tools/visual-studio. Pengambilan gambar & kritik visual: server.py."""
import re

TONES = ("cream", "ivory", "ink", "black", "wine")
DARK = ("ink", "black", "wine")
PHOTO_ASSETS = ("hero", "cover", "home", "footer", "bride", "groom") + tuple(f"gallery_{i:02d}" for i in range(1, 9)) + tuple(f"memory_{i:02d}" for i in range(1, 5))

# layout -> (kegunaan, field khusus, (min items, maks items) atau None)
LAYOUTS = {
    "brand": ("logo, tagline miring, satu kalimat", "", None),
    "statement": ("satu kalimat besar", "", None),
    "phones": ("1-3 HP berisi sampul tema asli", '"themes":["id1","id2","id3"]', None),
    "duo": ("laptop + HP satu tema", '"theme":"id"', None),
    "photo": ("foto tema di atas, teks di bawah", '"theme":"id","photo":"hero"', None),
    "photofull": ("foto tema memenuhi slide, teks di atasnya", '"theme":"id","photo":"gallery_02"', None),
    "steps": ("langkah bernomor", '"items":["...","..."] (3-4, maks 42 huruf)', (3, 4)),
    "guest": ("kartu Kepada Yth + dua nama tamu lain", '"items":["nama utama","nama","nama"]', (3, 3)),
    "rsvp": ("daftar kehadiran di dasbor", '"items":["Nama|Hadir","Nama|Ragu-ragu"] (3)', (3, 3)),
    "qr": ("QR asli + tiga kata alur", '"items":["Datang","Pindai","Tercatat"]', (3, 3)),
    "polaroid": ("foto polaroid + daftar pendek", '"theme":"id","photo":"gallery_01","listTitle":"...","items":[3-5],"caption":"...","date":"14 11 \'26"', (3, 5)),
    "packages": ("tiga paket; nama, isi, dan harga diisi sistem dari data live", "", None),
    "compare": ("dua kolom pembanding", '"left":{"title":"Cetak","items":[3]},"right":{"title":"Luxvite","items":[3]}', None),
    "ui": ("tangkapan layar asli di perangkat", '"image":"nama file aset UI"', None),
    "cta": ("logo, ajakan, tombol", '"button":"luxvite.id/demo"', None),
}
VISUAL_LAYOUTS = ("phones", "duo", "photo", "photofull", "polaroid", "ui")
DEFAULT_PHRASES = re.compile(
    r"wujudkan impian|momen (tak terlupakan|spesial|bahagia)mu|jangan lewatkan|segera pesan|yuk order|solusi terbaik|next level|unlock|"
    r"tahukah (kamu|anda)|kenapa harus|transparan dari awal|tanpa ribet|serba digital|era digital|di zaman sekarang", re.I)
TITLE_CASE = re.compile(r"^(?:[A-ZÀ-Ý][^\s]*\s+){3,}[A-ZÀ-Ý][^\s]*[.!?]?$")
PACKAGE_DESC = {"music": "undangan, daftar tamu, RSVP, dan musik latar", "qr_checkin": "resepsionis QR", "guest_memories": "kamera tamu",
                "custom_domain": "domain pribadi"}


def plain(s):
    return str(s or "").replace("*", "").strip()


def package_items(packages):
    """Isi slide paket selalu dari data live: agen tidak menulis harga."""
    rows, seen = [], set()
    for p in packages or []:
        caps = [c for c in (p.get("capabilities") or []) if c in PACKAGE_DESC and c not in seen]
        seen.update(caps)
        text = " dan ".join(PACKAGE_DESC[c] for c in caps)
        desc = (text[:1].upper() + text[1:] if not rows else f"Ditambah {text}") + "." if text else "Semua fitur paket sebelumnya."
        price = f"{int(p.get('price') or 0):,}".replace(",", ".")
        rows.append(f"{p.get('name')}|{desc}|Rp{price}")
    return rows


def _check_headline(text, where, errors):
    h = plain(text)
    if not h:
        errors.append(f"{where}: headline wajib")
        return
    if len(h) > 58 or len(h.split()) > 10:
        errors.append(f"{where}: headline maks 10 kata / 58 huruf (sekarang {len(h.split())} kata, {len(h)} huruf)")
    if len(re.findall(r"\*[^*]+\*", str(text))) != 1:
        errors.append(f"{where}: beri tepat satu bagian miring dengan *bintang*, mis. \"Setiap acara *punya wajahnya.*\"")
    if TITLE_CASE.match(h):
        errors.append(f"{where}: jangan Huruf Besar Di Tiap Kata; tulis seperti kalimat biasa")
    if DEFAULT_PHRASES.search(h):
        errors.append(f"{where}: kalimat klise (\"{DEFAULT_PHRASES.search(h).group(0)}\"); tulis hal yang spesifik")


def validate_slides(slides, fmt, theme_ids, assets):
    """Mengembalikan daftar galat. Galat = paket ditolak dan PIC memperbaiki, jadi setiap pesan menyebut cara memperbaikinya."""
    errors = []
    if not isinstance(slides, list) or any(not isinstance(s, dict) for s in slides):
        return ["slides wajib berupa daftar objek"]
    lo, hi = (1, 1) if fmt == "single" else (4, 8)
    if not lo <= len(slides) <= hi:
        errors.append(f"format {fmt} wajib {lo}-{hi} slide")
    layouts = [str(s.get("layout") or "") for s in slides]
    for i, (s, lay) in enumerate(zip(slides, layouts), start=1):
        w = f"slide {i}"
        if lay not in LAYOUTS:
            errors.append(f"{w}: layout harus salah satu dari {', '.join(LAYOUTS)}")
            continue
        if s.get("tone") not in TONES:
            errors.append(f"{w}: tone harus salah satu dari {', '.join(TONES)}")
        if not 2 <= len(plain(s.get("label"))) <= 28:
            errors.append(f"{w}: label wajib 2-28 huruf (label kecil di atas, mis. \"Hari-H\")")
        if lay not in ("packages", "brand"):
            _check_headline(s.get("headline"), w, errors)
        if len(plain(s.get("body"))) > 130:
            errors.append(f"{w}: body maks 130 huruf (dua baris), sekarang {len(plain(s.get('body')))}")
        if DEFAULT_PHRASES.search(plain(s.get("body"))):
            errors.append(f"{w}: body memuat kalimat klise")
        rng = LAYOUTS[lay][2]
        items = s.get("items") or []
        if rng and (not isinstance(items, list) or not rng[0] <= len(items) <= rng[1]):
            errors.append(f"{w}: layout {lay} butuh items {rng[0]}-{rng[1]}")
        elif rng and any(len(str(t)) > 42 for t in items):
            errors.append(f"{w}: tiap items maks 42 huruf")
        if lay == "rsvp" and any("|" not in str(t) for t in items):
            errors.append(f"{w}: items rsvp berformat \"Nama|Status\"")
        if lay == "compare":
            for side in ("left", "right"):
                col = s.get(side)
                if not isinstance(col, dict) or not plain(col.get("title")) or not 2 <= len(col.get("items") or []) <= 4:
                    errors.append(f"{w}: compare butuh {side}.title dan {side}.items (2-4)")
        themes = s.get("themes") if lay == "phones" else ([s.get("theme")] if lay in ("duo", "photo", "photofull", "polaroid") else [])
        if lay == "phones" and (not isinstance(themes, list) or not 1 <= len(themes) <= 3 or len(set(themes)) != len(themes)):
            errors.append(f"{w}: phones butuh themes 1-3 id tema berbeda")
            themes = []
        for t in themes:
            if theme_ids and t not in theme_ids:
                errors.append(f"{w}: tema '{t}' tidak aktif di katalog")
        if lay in ("photo", "photofull", "polaroid") and str(s.get("photo") or "hero") not in PHOTO_ASSETS:
            errors.append(f"{w}: photo harus salah satu dari {', '.join(PHOTO_ASSETS)}")
        if lay == "ui" and s.get("image") not in assets:
            errors.append(f"{w}: image harus salah satu aset UI: {', '.join(assets) or '(belum ada)'}")
    if fmt == "carousel" and not any("layout harus" in e for e in errors) and len(slides) >= 4:
        if layouts[0] in ("statement", "cta", "packages", "steps"):
            errors.append("slide 1 harus visual yang menghentikan jempol (phones, duo, photo, photofull, polaroid, guest, qr, rsvp, compare, brand, atau ui)")
        if layouts[-1] not in ("cta", "packages"):
            errors.append("slide terakhir harus cta (atau packages)")
        if len(set(layouts)) < min(4, len(layouts)):
            errors.append("minimal 4 layout berbeda dalam satu carousel")
        if any(a == b for a, b in zip(layouts, layouts[1:])):
            errors.append("layout yang sama tidak boleh berurutan")
        if sum(x in VISUAL_LAYOUTS for x in layouts) < 2:
            errors.append(f"minimal 2 slide bergambar nyata ({', '.join(VISUAL_LAYOUTS)})")
        if layouts.count("statement") > 1:
            errors.append("layout statement maksimal 1 kali")
        tones = [("black" if la == "photofull" else s.get("tone")) for s, la in zip(slides, layouts)]
        if len(set(tones)) < 3:
            errors.append("pakai minimal 3 tone berbeda supaya carousel berirama")
        if all(t in DARK for t in tones) or not any(t in DARK for t in tones):
            errors.append("selang-seling slide terang (cream/ivory) dan gelap (ink/black/wine)")
        photos = [(s.get("theme"), s.get("photo") or "hero") for s, la in zip(slides, layouts) if la in ("photo", "photofull", "polaroid")]
        if len(set(photos)) != len(photos):
            errors.append("foto yang sama dipakai dua kali; ganti nilai photo")
    return errors


def validate_reel(req, theme_ids, assets, on_hold=(), taken=()):
    errors = []
    kind = str(req.get("kind") or "tema")
    if kind not in ("tema", "alur", "remotion"):
        return ["kind harus tema, alur, atau remotion"]
    caption = plain(req.get("caption"))
    if not 40 <= len(caption) <= 900:
        errors.append("caption final wajib 40-900 huruf")
    if "luxvite.id" not in caption:
        errors.append("caption wajib memuat ajakan ke luxvite.id/demo")

    def check_theme(t, where):
        if not t or (theme_ids and t not in theme_ids):
            errors.append(f"{where}: tema '{t}' tidak aktif di katalog")
        elif t in on_hold:
            errors.append(f"{where}: tema '{t}' ditahan sampai foto demonya diperbaiki; pilih tema lain")

    texts = [caption]
    if kind == "tema":
        theme = str(req.get("theme") or "")
        check_theme(theme, "theme")
        if theme in taken and not req.get("ceoAsked"):
            errors.append(f"tema '{theme}' sudah tayang atau masih ada di Siap Posting; pilih tema lain")
        if not 2 <= len(plain(req.get("title"))) <= 22:
            errors.append("title wajib nama tema, 2-22 huruf")
        sub = plain(req.get("subtitle"))
        texts.append(sub)
        if not 12 <= len(sub) <= 44:
            errors.append(f"subtitle 12-44 huruf, satu kalimat yang menggambarkan rupa tema (sekarang {len(sub)})")
        if DEFAULT_PHRASES.search(sub) or re.search(r"dirancang untuk|cerita cinta|kemewahan|sempurna", sub, re.I):
            errors.append("subtitle generik; sebut warna, bahan, atau suasana yang terlihat (acuan: \"Merah dan emas adat Bugis.\")")
        if not re.match(r"^[^—\n]{2,30} — ", caption):
            errors.append("caption dimulai \"<Nama tema> — <rupa tema>.\"")
        if str(req.get("photo") or "hero") not in PHOTO_ASSETS:
            errors.append(f"photo harus salah satu dari {', '.join(PHOTO_ASSETS)}")
        if not 2 <= len(plain(req.get("label") or "Tema")) <= 26:
            errors.append("label maks 26 huruf (mis. \"Tema adat\")")
    elif kind == "remotion":
        comp = str(req.get("composition") or "DynamicStoryReels").strip()
        if comp not in ("DynamicStoryReels", "GuestCameraStoryReels"):
            errors.append("composition harus DynamicStoryReels atau GuestCameraStoryReels")
        texts += [plain(req.get("kicker")), plain(req.get("ctaHeadline")), " ".join(plain(x) for x in (req.get("tags") or []))]
        if comp == "DynamicStoryReels":
            scenes = req.get("scenes")
            if not isinstance(scenes, list) or not 3 <= len(scenes) <= 6 or any(not isinstance(s, dict) for s in scenes):
                return errors + ["remotion DynamicStoryReels butuh 3-6 scenes"]
            for i, s in enumerate(scenes, start=1):
                w = f"adegan {i}"
                _check_headline(s.get("headline"), w, errors)
                if len(plain(s.get("headline"))) > 48:
                    errors.append(f"{w}: headline maks 48 huruf")
                lead_words = (plain(s.get("lead")) + " " + plain(s.get("accent"))).split()
                if not 4 <= len(lead_words) <= 18:
                    errors.append(f"{w}: lead + accent total 4-18 kata")
                if s.get("theme"):
                    check_theme(str(s.get("theme")), w)
                if s.get("uiAsset") and s["uiAsset"] not in assets:
                    errors.append(f"{w}: uiAsset harus salah satu aset UI: {', '.join(assets) or '(belum ada)'}")
                texts += [plain(s.get("headline")), plain(s.get("sub")), plain(s.get("lead")), plain(s.get("accent")), plain(s.get("voice"))]
    else:
        scenes = req.get("scenes")
        if not isinstance(scenes, list) or not 4 <= len(scenes) <= 7 or any(not isinstance(s, dict) for s in scenes):
            return errors + ["alur butuh 4-7 scenes"]
        kinds = []
        for i, s in enumerate(scenes, start=1):
            w = f"adegan {i}"
            _check_headline(s.get("title"), w, errors)
            if len(plain(s.get("title"))) > 38:
                errors.append(f"{w}: title maks 38 huruf (dua baris)")
            if not 2 <= len(plain(s.get("step"))) <= 24:
                errors.append(f"{w}: step 2-24 huruf, mis. \"01 · Pilih tema\"")
            if not 4 <= len(plain(s.get("caption")).split()) <= 14 or len(plain(s.get("caption"))) > 88:
                errors.append(f"{w}: caption 4-14 kata, maks 88 huruf (teks berjalan dua baris)")
            texts += [plain(s.get("title")), plain(s.get("caption")), plain(s.get("voice"))]
            v = s.get("visual") if isinstance(s.get("visual"), dict) else {}
            kinds.append(v.get("type"))
            if v.get("type") == "fan":
                th = v.get("themes")
                if not isinstance(th, list) or len(th) != 3:
                    errors.append(f"{w}: visual fan butuh 3 themes")
                else:
                    for t in th:
                        check_theme(t, w)
            elif v.get("type") in ("phone", "laptop"):
                if v.get("image"):
                    if v["image"] not in assets:
                        errors.append(f"{w}: image harus salah satu aset UI: {', '.join(assets) or '(belum ada)'}")
                else:
                    check_theme(v.get("theme"), w)
            else:
                errors.append(f"{w}: visual.type harus phone, laptop, atau fan")
        if len(set(kinds)) < 2:
            errors.append("pakai minimal 2 jenis visual (phone, laptop, fan)")
    if any(re.search(r"\bRp\s?\d", t) for t in texts):
        errors.append("Reels tanpa harga (aturan CEO)")
    return errors


def caption_errors(caption):
    c = str(caption or "").strip()
    out = []
    if not 60 <= len(c) <= 1200:
        out.append("caption final 60-1200 huruf")
    if "luxvite.id" not in c:
        out.append("caption wajib memuat ajakan ke luxvite.id")
    if DEFAULT_PHRASES.search(c):
        out.append(f"caption memuat kalimat klise (\"{DEFAULT_PHRASES.search(c).group(0)}\")")
    if re.match(r"^(halo|hai|hi|selamat)\b", c, re.I):
        out.append("caption jangan dibuka sapaan; baris pertama langsung hal yang menarik")
    return out


def tool_guide(theme_list, assets):
    lay = "\n".join(f"- {k}: {v[0]}" + (f" — {v[1]}" if v[1] else "") for k, v in LAYOUTS.items())
    return (
        "HASIL KERJA SOCIAL WAJIB BERUPA KONTEN JADI (bukan rencana). Gaya visual dikunci ke konten acuan CEO; tugasmu memilih komposisi dan menulis isinya.\n"
        "1) Carousel (4-8 slide) / single (1 slide) → PNG 1080x1350:\n"
        '[[POST_PACKAGE:{"title":"judul internal","platform":"instagram","format":"carousel","slides":[{"layout":"phones","tone":"ink","label":"Tema",'
        '"headline":"Setiap acara *punya wajahnya.*","body":"maks 130 huruf","themes":["id1","id2","id3"]}],"caption":"caption final","hashtags":["luxvite"],"postTime":"Rabu 2026-12-02 19:00"}]]\n'
        f"tone: {', '.join(TONES)}. headline memakai *bintang* untuk bagian miring berwarna. Layout dan field khususnya:\n{lay}\n"
        f"photo: {', '.join(PHOTO_ASSETS)}.\n"
        "2) Reels tema (29-40 detik, demo asli dibuka dan di-scroll):\n"
        '[[REEL_REQUEST:{"kind":"tema","theme":"id","label":"Tema adat","title":"Bugis","subtitle":"Merah dan emas adat Bugis.","photo":"hero","caption":"Bugis — ...","hashtags":["luxvite"],"postTime":"..."}]]\n'
        "3) Reels alur (20-60 detik, menjelaskan cara kerja atau fitur per adegan):\n"
        '[[REEL_REQUEST:{"kind":"alur","title":"judul internal","scenes":[{"step":"Luxvite Studio","title":"Undangan editorial, *beres malam ini*","caption":"teks berjalan 4-14 kata",'
        '"voice":"kalimat narasi (opsional)","visual":{"type":"phone","theme":"id"}}],"caption":"...","hashtags":["luxvite"],"postTime":"..."}]]\n'
        'visual: {"type":"phone|laptop","theme":"id"} atau {"type":"phone|laptop","image":"aset UI"} atau {"type":"fan","themes":["a","b","c"]}.\n'
        "4) Reels Remotion (cerita editorial motion-graphics React + narasi suara otomatis):\n"
        '[[REEL_REQUEST:{"kind":"remotion","title":"judul internal","kicker":"LUXVITE • CERITA HARI-H","ctaHeadline":"Cerita Hari Bahagia,\\n*Tertata Rapi*","tags":["Undangan Digital","QR Buku Tamu"],'
        '"scenes":[{"chapter":"01 / CERITA","label":"Momen Tamu","badge":"POV RESEPSI","headline":"Tawa Spontan *Meja Sahabat*","sub":"subjudul singkat","lead":"kalimat pembuka bawah","accent":"penekanan miring","theme":"id","voice":"kalimat narasi suara"}],"caption":"...","hashtags":["luxvite"],"postTime":"..."}]]\n'
        "Setelah dirender, hasilnya DILIHAT dan dibandingkan dengan konten acuan; skor < 7 ditolak dengan catatan. Perbaiki sesuai catatan lalu kirim ulang tag lengkap.\n"
        f"Aset UI asli (namanya menjelaskan isinya): {', '.join(assets) or '(belum ada)'}.\nTema aktif: {', '.join(theme_list) or '(gagal dibaca)'}.\nSemua angka dan fitur wajib sesuai FAKTA LIVE."
    )
