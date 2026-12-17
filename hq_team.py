"""Tim Inti: satu-satunya sumber kebenaran untuk siapa bekerja apa, hasil apa yang ditagih, dan berapa target mingguannya.

Prinsip:
- Satu tugas = satu penanggung jawab (PIC) + satu pemeriksa yang berbeda orang. Tidak ada tugas yang dibagi ke 3 staf.
- Setiap orang punya satu jenis hasil yang bisa dihitung. Kuota minggu ini habis = tim berhenti, bukan mencari-cari tugas baru.
- Angka kinerja dihitung dari catatan pekerjaan yang lulus QA dan keputusan CEO, bukan dari klaim agen.

Modul ini murni (tanpa I/O) supaya bisa diuji tanpa server.
"""
import copy
import re
import time
from datetime import datetime, timedelta

GM_ID = 10
DEPT_KEYS = ("SOCIAL", "THEMES", "GROWTH", "ENGINEERING", "FINANCE", "ADMIN")

# kpi.scope: "pic" = hasil yang ia kerjakan sendiri; "dept" = hasil seluruh departemennya (untuk lead yang memeriksa, bukan membuat);
# "business" = angka bisnis live (khusus GM). kpi.target = jumlah hasil lulus QA per minggu.
TEAM = [
    {
        "id": 10, "skill": "luxvite-strategi-bisnis", "name": "Raka", "room": "ADMIN", "lead": True, "role": "General Manager",
        "job": "Memegang target order: menetapkan 1-2 percobaan tiap minggu (pemilik + ukuran), menghentikan kerja yang tidak menuju order (kecuali tema), dan melapor ke CEO tiap Jumat.",
        "output": "Laporan target order mingguan + percobaan minggu depan",
        "kpi": {"scope": "business", "target": 0, "label": "Order lunas & omzet bulan ini vs target CEO"},
        "kw": [], "shirtColor": 0xf59e0b, "hairColor": 0x1c1917,
    },
    {
        "id": 17, "skill": "luxvite-social-konten", "name": "Senna", "room": "SOCIAL", "lead": True, "role": "Lead Konten & QA Social",
        "job": "Menyusun kalender konten 7 hari, lalu memeriksa setiap carousel dan Reels sebelum masuk Siap Posting.",
        "output": "7 konten lulus QA per minggu (hasil Cleo + Arka)",
        "kpi": {"scope": "dept", "target": 7, "label": "Konten siap posting / minggu"},
        "kw": [], "shirtColor": 0xa855f7, "hairColor": 0x1e1b4b,
    },
    {
        "id": 2, "skill": "luxvite-social-konten", "name": "Cleo", "room": "SOCIAL", "lead": False, "role": "Pembuat Carousel & Caption",
        "job": "Membuat carousel jadi (slide PNG + caption + hashtag + jam tayang) dari kalender Senna.",
        "output": "POST_PACKAGE",
        "kpi": {"scope": "pic", "target": 4, "label": "Carousel lulus QA / minggu"},
        "kw": ["carousel", "slide", "feed", "single", "bio"], "shirtColor": 0xf43f5e, "hairColor": 0x3b0764,
    },
    {
        "id": 1, "skill": "luxvite-reels", "name": "Arka", "room": "SOCIAL", "lead": False, "role": "Pembuat Reels & TikTok",
        "job": "Membuat video Reels dari demo tema asli (MP4 + caption tanpa harga + jam tayang).",
        "output": "REEL_REQUEST",
        "kpi": {"scope": "pic", "target": 3, "label": "Reels lulus QA / minggu"},
        "kw": ["reel", "reels", "video", "tiktok", "shorts"], "shirtColor": 0xec4899, "hairColor": 0x0f172a,
    },
    {
        "id": 5, "skill": "luxvite-theme-lab", "name": "Bima", "room": "THEMES", "lead": True, "role": "Lead Produk Tema & Kurator Desain",
        "job": "Meriset tren dari sumber web, memilih konsep yang belum ada di katalog, dan mengkritik tampilan draf sampai lolos.",
        "output": "3 tema per minggu lolos kritik visual >= 7 dan terbit setelah cek Dimas (dikerjakan Vino)",
        "kpi": {"scope": "dept", "target": 3, "label": "Tema lolos / minggu"},
        "kw": ["riset tren", "portfolio", "kurasi"], "shirtColor": 0xf97316, "hairColor": 0x1c1917,
    },
    {
        "id": 13, "skill": "luxvite-theme-lab", "name": "Vino", "room": "THEMES", "lead": False, "role": "Desainer & Pengembang Tema",
        "job": "Menulis brief per seksi dan master tema baru di Theme Atelier sampai masuk Draft Themes.",
        "output": "THEME_DRAFT",
        "kpi": {"scope": "pic", "target": 3, "label": "Tema terkirim / minggu"},
        "kw": ["tema", "draf", "master", "html", "palet", "desain", "theme", "builder"], "shirtColor": 0x6366f1, "hairColor": 0x1e293b,
    },
    {
        "id": 15, "skill": "luxvite-mitra-wo", "name": "Aldo", "room": "GROWTH", "lead": True, "role": "Lead Growth & Mitra WO",
        "job": "Menyiapkan kupon kampanye dalam batas Finance dan materi promo saat diminta. Tidak mencari calon mitra.",
        "output": "OUTPUT_FILE (materi promo)",
        "kpi": {"scope": "pic", "target": 0, "label": "Materi promo / minggu (sesuai permintaan)"},
        "kw": ["mitra", "wo", "mua", "eo", "fotografer", "venue", "outreach", "b2b", "partner", "kupon", "komunitas"], "shirtColor": 0x10b981, "hairColor": 0x1e293b,
    },
    {
        "id": 6, "skill": "luxvite-funnel-seo", "name": "Tara", "room": "GROWTH", "lead": False, "role": "Funnel, SEO & Konversi",
        "job": "Mencari kebocoran funnel dari angka live lalu menulis perbaikannya, dan menerbitkan artikel SEO utuh.",
        "output": "OUTPUT_FILE (artikel SEO atau laporan funnel)",
        "kpi": {"scope": "pic", "target": 2, "label": "Artikel + laporan funnel / minggu"},
        "kw": ["seo", "artikel", "blog", "funnel", "konversi", "draf gratis", "landing", "checkout", "iklan", "ads", "kpi", "data", "retensi"],
        "shirtColor": 0x14b8a6, "hairColor": 0x0f172a,
    },
    {
        "id": 8, "skill": "luxvite-client-ops", "name": "Putri", "room": "ADMIN", "lead": True, "role": "CS & Operasional Klien",
        "job": "Menyiapkan jawaban WhatsApp, panduan OTP/pembayaran/domain/QR hari-H, dan kalimat undangan untuk klien.",
        "output": "OUTPUT_FILE (balasan atau panduan klien)",
        "kpi": {"scope": "pic", "target": 1, "label": "Panduan/balasan CS siap pakai / minggu"},
        "kw": ["cs", "klien", "otp", "faq", "dns", "domain", "qr", "resepsionis", "panduan", "onboarding", "whatsapp", "kalimat"],
        "shirtColor": 0x0ea5e9, "hairColor": 0x1e293b,
    },
    {
        "id": 22, "skill": "luxvite-engineering", "name": "Arya", "room": "ENGINEERING", "lead": True, "role": "Engineering & Kesehatan Server",
        "job": "Memeriksa kesehatan produksi, log pembayaran, dan backup dari tool live, lalu menulis temuan yang bisa langsung dikerjakan developer.",
        "output": "OUTPUT_FILE (laporan kesehatan + temuan)",
        "kpi": {"scope": "pic", "target": 1, "label": "Laporan kesehatan sistem / minggu"},
        "kw": ["server", "health", "log", "backup", "midtrans", "webhook", "bug", "mcp", "keamanan", "deploy"], "shirtColor": 0xef4444, "hairColor": 0x0f172a,
    },
    {
        "id": 29, "skill": "luxvite-finance", "name": "Tika", "room": "FINANCE", "lead": True, "role": "Keuangan & Anti-Rugi",
        "job": "Menjawab satu pertanyaan tiap minggu: bisnis sehat atau tidak, berapa order lagi menuju BEP, dan batas kupon yang aman.",
        "output": "OUTPUT_FILE (laporan kesehatan keuangan)",
        "kpi": {"scope": "pic", "target": 1, "label": "Laporan kesehatan keuangan / minggu"},
        "kw": ["keuangan", "bep", "margin", "opex", "kupon", "diskon", "pajak", "laba", "omzet"], "shirtColor": 0xeab308, "hairColor": 0x292524,
    },
]

TEAM_BY_ID = {m["id"]: m for m in TEAM}
USED_BASED_ROOMS = ("SOCIAL", "THEMES")
GM = TEAM_BY_ID[GM_ID]

# Bukti kerja yang ditulis sistem (bukan agen) saat hasil benar-benar tersimpan.
EVIDENCE_BY_DEPT = {
    # "✅ Posting " ditempel sistem setelah social.publish berhasil (tayang atau masuk antrean persetujuan posting pertama).
    "SOCIAL": ("✅ Paket posting tersimpan", "✅ Reels dirender", "✅ Posting "),
    "THEMES": ("✅ Draf tema",),
    "GROWTH": ("✅ File hasil kerja tersimpan", "✅ Kampanye DM diajukan"),
    "ADMIN": ("✅ File hasil kerja tersimpan", "✅ Draf balasan email tersimpan", "✅ Draf balasan DM tersimpan"),
    "ENGINEERING": ("✅ File hasil kerja tersimpan",),
    "FINANCE": ("✅ File hasil kerja tersimpan",),
}
FILE_EVIDENCE = "✅ File hasil kerja tersimpan"

# Hasil yang menumpuk belum disentuh CEO: di atas ambang ini tim berhenti berproduksi sampai CEO memakai/menolak sebagian.
BACKLOG_LIMIT = {"SOCIAL": 14}
BACKLOG_LIMIT_DEFAULT = 8
# Percobaan gagal/revisi yang masih ditoleransi per minggu di atas kuota hasil.
EXTRA_ATTEMPTS_PER_WEEK = 2
# Pengatur laju kerja mandiri setelah target minimum mingguan tercapai.
EXTRA_ACTIVE_LIMIT = 2
STUCK_UNRESOLVED_LIMIT = 6

PERF_RESULTS = ("PASS", "REVISI", "BUTUH_CEO", "GAGAL")
# Status yang berhenti menunggu CEO: tidak boleh dijalankan ulang oleh GM/autopilot.
STUCK_STATUSES = ("REVISI", "GAGAL", "BUTUH_CEO")
RUNNABLE_STATUSES = ("TODO", "IN_PROGRESS")

# Pekerjaan wajib mingguan yang isinya selalu sama: dibuat sistem tanpa panggilan AI untuk merencanakan.
ROUTINES = {
    22: ("Laporan kesehatan sistem mingguan",
         "Baca luxvite_get_platform_health dan luxvite_get_ops_logs, lalu tulis SATU laporan (OUTPUT_FILE md) berisi: status HTTP & rilis, latensi DB, "
         "backup terakhir, jumlah & status webhook pembayaran, error 7 hari, dan maksimal 5 temuan (bukti, dampak ke order, langkah perbaikan, prioritas). "
         "Yang tidak terbaca dari tool ditulis 'belum terverifikasi' pada satu bagian tersendiri; itu bukan alasan laporan gagal."),
    29: ("Laporan kesehatan keuangan mingguan",
         "Baca luxvite_get_finance_report, luxvite_get_business_kpi_report, dan buku kas lokal, lalu tulis SATU laporan (OUTPUT_FILE md) berisi: pendapatan bulan ini, "
         "pengeluaran tetap, laba/rugi, estimasi PPh 0,5%, margin per paket, berapa order lagi menuju BEP, batas kupon aman, status SEHAT/WASPADA/TIDAK SEHAT, "
         "dan 3 saran untuk GM. Selisih antara MCP dan buku kas ditulis sebagai catatan, bukan alasan laporan gagal."),
    6: ("Laporan funnel mingguan",
        "Baca luxvite_get_business_kpi_report (7 hari), lalu tulis SATU laporan (OUTPUT_FILE md): angka tiap tahap (pendaftar -> Draf Gratis -> order -> lunas), "
        "tahap bocor terbesar, dan 3 perbaikan konkret lengkap dengan teks pengganti yang siap ditempel developer."),
}


def _as_agent(m):
    return {"id": m["id"], "name": m["name"], "role": m["role"], "room": m["room"], "model": "Gemini 4 Neon (High)",
            "shirtColor": m["shirtColor"], "hairColor": m["hairColor"], "job": m["job"], "output": m["output"], "kpiLabel": m["kpi"]["label"]}


def roster_agents():
    return [_as_agent(m) for m in TEAM]


def build_squads():
    """Bentuk DEPT_SQUADS: manager = lead departemen, staff = pembuat hasil selain lead. GM berdiri di luar squad."""
    squads = {}
    for d in DEPT_KEYS:
        members = [m for m in TEAM if m["room"] == d and m["id"] != GM_ID]
        lead = next(m for m in members if m["lead"])
        squads[d] = {
            "manager": {"id": lead["id"], "name": lead["name"], "role": lead["role"]},
            "staff": [{"id": m["id"], "name": m["name"], "role": m["role"], "kw": m["kw"]} for m in members if m is not lead],
        }
    return squads


def makers(dept):
    """Orang yang membuat hasil di departemen ini (lead ber-KPI 'dept' hanya memeriksa, tidak membuat)."""
    return [m for m in TEAM if m["room"] == dept and m["kpi"]["scope"] == "pic"]


def pick_pic(dept, text, pic_id=None, delivered=None):
    """Satu PIC per tugas, ditentukan kode (tanpa panggilan AI): pilihan eksplisit > kata kunci terbanyak > paling tertinggal dari target."""
    pool = makers(dept)
    if not pool:
        raise ValueError(f"Departemen {dept} tidak punya pembuat hasil.")
    if pic_id is not None:
        # Pilihan eksplisit dihormati untuk siapa pun di departemen itu, termasuk GM/lead (mis. CEO menugaskan Raka langsung).
        chosen = next((m for m in pool if m["id"] == int(pic_id)), None) or next(
            (m for m in TEAM if m["id"] == int(pic_id) and m["room"] == dept), None)
        if chosen:
            return chosen
    low = str(text or "").lower()
    delivered = delivered or {}

    def rank(m):
        hits = sum(1 for kw in m["kw"] if re.search(rf"(?<![a-z]){re.escape(kw)}(?![a-z])", low))
        return (hits, m["kpi"]["target"] - int(delivered.get(m["id"], 0)))

    return max(pool, key=rank)


def checker_for(pic, dept):
    """Pemeriksa selalu orang lain: lead departemen, atau GM bila lead itu sendiri yang mengerjakan."""
    lead = next(m for m in TEAM if m["room"] == dept and m["lead"] and m["id"] != GM_ID)
    return GM if pic["id"] == lead["id"] else lead


def has_evidence(dept, text, task_text=""):
    """Gerbang pertama tanpa AI: hasil tanpa bukti tersimpan langsung dikembalikan, QA tidak perlu dipanggil."""
    out = str(text or "")
    if any(mark in out for mark in EVIDENCE_BY_DEPT.get(dept, (FILE_EVIDENCE,))):
        return True
    # Dept Themes juga mengerjakan tugas non-draf (data demo, usulan portfolio): untuk itu file hasil sudah cukup.
    if dept == "THEMES" and FILE_EVIDENCE in out:
        return not re.search(r"\b(draf tema|theme_draft|tema baru|draft tema)\b", str(task_text or "").lower())
    return False


_STOP = {"dan", "untuk", "yang", "di", "ke", "dari", "dengan", "atau", "luxvite", "id", "siap", "pakai", "susun", "buat", "hasil", "the", "konten",
         "senin", "selasa", "rabu", "kamis", "jumat", "sabtu", "minggu"}


def title_tokens(title):
    return {w for w in re.findall(r"[a-z0-9]{2,}", str(title or "").lower()) if w not in _STOP and not w.isdigit()}


def find_duplicate(title, dept, tasks, threshold=0.5, now_ts=None):
    """Pengulangan = judul serupa di departemen yang sama dan masih relevan: sedang berjalan, selesai minggu ini,
    atau menunggu CEO <= 14 hari. Laporan rutin minggu lalu bukan pengulangan."""
    want = title_tokens(title)
    if not want:
        return None
    now_ts = now_ts if now_ts is not None else time.time()
    this_week = time.strftime("%Y-%m-%d", time.localtime(week_start(now_ts)))
    two_weeks = time.strftime("%Y-%m-%d", time.localtime(now_ts - 14 * 86400))
    for t in tasks or []:
        if str(t.get("dept") or "").upper() != dept:
            continue
        status, day = str(t.get("status") or "").upper(), str(t.get("updatedAt") or "")[:10]
        if (status == "DONE" and day < this_week) or (status in STUCK_STATUSES and day < two_weeks):
            continue
        have = title_tokens(t.get("title"))
        if have and len(want & have) / len(want | have) >= threshold:
            return t
    return None


def week_start(now_ts=None):
    d = datetime.fromtimestamp(now_ts if now_ts is not None else time.time())
    monday = (d - timedelta(days=d.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    return monday.timestamp()


def _week_events(events, now_ts=None):
    ws = week_start(now_ts)
    return [e for e in events or [] if ws <= float(e.get("ts") or 0) < ws + 7 * 86400]


def _latest_per_task(events):
    """Satu tugas dihitung sekali, dengan hasil terakhirnya (revisi yang akhirnya lulus = 1 PASS)."""
    out = {}
    for e in sorted(events, key=lambda x: float(x.get("ts") or 0)):
        out[str(e.get("taskId"))] = e
    return out


def delivered_by_pic(events, now_ts=None):
    cnt = {}
    for e in _latest_per_task(_week_events(events, now_ts)).values():
        if e.get("result") == "PASS":
            cnt[e.get("picId")] = cnt.get(e.get("picId"), 0) + 1
    return cnt


def dept_target(dept):
    return sum(m["kpi"]["target"] for m in makers(dept))


def dept_quota(dept, events, active_tasks=0, backlog=0, now_ts=None):
    """Boleh/tidaknya departemen membuat tugas baru sendiri, dengan alasan yang bisa dibaca CEO.
    Target mingguan adalah MINIMUM, bukan batas atas: setelah tercapai, kerja lanjutan digerakkan strategi tim (target bisnis,
    rapat, usulan antar departemen). Yang menahan hanya pengatur laju: tugas kembar, terlalu banyak yang berjalan paralel,
    hasil menumpuk belum terpakai, atau revisi/gagal yang belum selesai menumpuk."""
    latest = [e for e in _latest_per_task(_week_events(events, now_ts)).values() if e.get("dept") == dept]
    passed = sum(1 for e in latest if e.get("result") == "PASS")
    unresolved = len(latest) - passed
    target = dept_target(dept)
    limit = BACKLOG_LIMIT.get(dept, BACKLOG_LIMIT_DEFAULT)
    base = {"passed": passed, "target": target}
    if passed < target and passed + active_tasks >= target:
        return {**base, "open": False, "code": "target", "reason": f"target minimum minggu ini sedang dikerjakan ({passed}/{target})"}
    if passed >= target and active_tasks >= EXTRA_ACTIVE_LIMIT:
        return {**base, "open": False, "code": "busy", "reason": f"{active_tasks} tugas lanjutan masih berjalan (batas paralel {EXTRA_ACTIVE_LIMIT}); target minimum sudah {passed}/{target}"}
    if unresolved >= STUCK_UNRESOLVED_LIMIT:
        # Tanpa judul, rapat pernah membaca "9 tugas" Themes sebagai "9 tema rusak di toko" lalu mengejarnya berhari-hari.
        names = "; ".join(f"'{str(e.get('title') or '')[:45]}'" for e in [x for x in latest if x.get("result") != "PASS"][:3])
        return {**base, "open": False, "code": "stuck", "reason":
                f"{unresolved} tugas revisi/gagal belum selesai (tugas kerja internal tim, BUKAN produk atau tema yang rusak di toko; "
                f"contoh: {names}); tim mendiagnosis penyebabnya dulu"}
    if backlog >= limit:
        return {**base, "open": False, "code": "backlog", "reason": f"{backlog} hasil belum dipakai (batas {limit}); produksi berhenti dulu"}
    return {**base, "open": True, "code": "", "reason": ""}


# Laporan Jumat GM kepada CEO (arahan CEO 17 Des 2026): empat baris, berbasis angka dari alat, bukan dokumen panjang.
GM_REPORT_TITLE = "Laporan target order mingguan"
GM_REPORT_INSTRUCTION = (
    "Kamu Raka, pemegang target order (10 orang coba gratis dan 1 pembayar sampai 31 Des 2026; target berikutnya ditetapkan CEO). "
    "Tulis SATU laporan singkat (OUTPUT_FILE md) dengan empat baris wajib:\n"
    "1. Angka minggu ini dari alat (luxvite_get_business_kpi_report): pendaftar, coba gratis, order lunas, dibanding minggu lalu. Yang tidak terbaca tulis 'belum terbaca'.\n"
    "2. Yang dicoba minggu ini, dengan bukti (file, posting tayang, angka). Tanpa bukti = tulis 'tidak dijalankan'.\n"
    "3. Hasilnya: berhasil, gagal, atau belum terukur. Cara yang gagal dua minggu berturut-turut WAJIB diganti, bukan diulang.\n"
    "4. Yang kamu butuhkan dari CEO (tindakan yang hanya CEO bisa), maksimal 3.\n"
    "Lalu 1-2 percobaan minggu depan: pemilik, langkah, ukuran berhasil, kapan dinilai, hanya dengan kemampuan yang benar-benar ada "
    "(tim tidak bisa mengirim DM atau menyapa orang). Teruskan ke pemiliknya lewat team propose."
)
GM_REPORT_WEEKDAY = 4  # Jumat


def routine_due(dept, events, tasks, now_ts=None):
    """(PIC, judul, instruksi) pekerjaan wajib minggu ini yang belum dibuat, atau None."""
    now_ts = now_ts if now_ts is not None else time.time()
    if (dept == GM["room"] and datetime.fromtimestamp(now_ts).weekday() >= GM_REPORT_WEEKDAY
            and not find_duplicate(GM_REPORT_TITLE, dept, tasks, threshold=0.9, now_ts=now_ts)):
        return GM, GM_REPORT_TITLE, GM_REPORT_INSTRUCTION
    for m in underfilled_makers(dept, events, now_ts):
        if m["id"] in ROUTINES:
            title, instr = ROUTINES[m["id"]]
            if not find_duplicate(title, dept, tasks, threshold=0.9, now_ts=now_ts):
                return m, title, instr
    return None


def underfilled_makers(dept, events, now_ts=None):
    got = delivered_by_pic(events, now_ts)
    return [m for m in makers(dept) if got.get(m["id"], 0) < m["kpi"]["target"]]


def _calls_of(name, usage):
    return sum(1 for u in usage if str(u.get("agentName") or "").split(" (")[0].replace("👑", "").replace("⭐", "").strip() == name)


def build_scoreboard(events, queue, usage, business=None, tasks=None, now_ts=None):
    """Papan Kinerja: angka per orang minggu ini. business = metrik live {key: {actual, target}} untuk GM."""
    now_ts = now_ts if now_ts is not None else time.time()
    ws = week_start(now_ts)
    week = _week_events(events, now_ts)
    latest = _latest_per_task(week)
    week_day = time.strftime("%Y-%m-%d", time.localtime(ws))
    week_usage = [u for u in usage or [] if float(u.get("tsEpoch") or 0) >= ws]
    elapsed = min(1.0, max(0.0, (now_ts - ws) / (7 * 86400)))
    rows = []
    for m in TEAM:
        kpi = m["kpi"]
        mine = [e for e in latest.values() if (e.get("dept") == m["room"] if kpi["scope"] == "dept" else e.get("picId") == m["id"])]
        done = sum(1 for e in mine if e.get("result") == "PASS")
        first = sum(1 for e in mine if e.get("result") == "PASS" and int(e.get("round") or 0) == 0)
        waiting = [t for t in tasks or [] if t.get("status") in STUCK_STATUSES
                   and (str(t.get("dept") or "").upper() == m["room"] if kpi["scope"] == "dept" else t.get("picId") == m["id"])]
        names = {x["name"] for x in makers(m["room"])} if kpi["scope"] == "dept" else {m["name"]}
        outs = [q for q in queue or [] if str(q.get("agentName") or "").split(" (")[0] in names
                and str(q.get("decidedAt") or q.get("createdAt") or "")[:10] >= week_day]
        target = kpi["target"]
        row = {
            "id": m["id"], "name": m["name"], "role": m["role"], "room": m["room"], "job": m["job"], "output": m["output"],
            "kpi": kpi["label"], "scope": kpi["scope"], "target": target, "done": done,
            "percent": min(100, round(done * 100 / target)) if target else None,
            "firstPassPct": round(first * 100 / len(mine)) if mine else None,
            "finished": len(mine),
            "used": sum(1 for q in outs if q.get("status") in ("POSTED", "DIPAKAI")),
            "rejected": sum(1 for q in outs if q.get("status") == "REJECTED"),
            "waitingCeo": len(waiting),
            "calls": _calls_of(m["name"], week_usage),
            "checked": sum(1 for e in week if e.get("checkerId") == m["id"]),
        }
        if kpi["scope"] == "business":
            with_target = [b for b in business or [] if b.get("target")]
            row["business"] = business or []
            if not with_target:
                row["status"], row["note"] = "BELUM DITETAPKAN", "CEO belum menetapkan target order/omzet"
            else:
                pct = [min(100, round(b["actual"] * 100 / b["target"])) for b in with_target if b.get("actual") is not None]
                row["percent"] = round(sum(pct) / len(pct)) if pct else None
                row["status"] = "TIDAK TERBACA" if not pct else ("TERCAPAI" if row["percent"] >= 100 else ("SESUAI JALUR" if row["percent"] >= 60 else "TERTINGGAL"))
                row["note"] = "rata-rata capaian target bisnis"
        else:
            # Social & Themes dinilai dari hasil yang benar-benar dipakai (posting tayang, tema terbit), bukan sekadar lulus QA.
            if m["room"] in USED_BASED_ROOMS:
                lulus = done
                done = row["used"]
                row["done"] = done
                row["percent"] = min(100, round(done * 100 / target)) if target else None
            if done >= target:
                row["status"] = "TERCAPAI"
            elif waiting and done + len(waiting) >= target:
                row["status"] = "MENUNGGU CEO"
            elif done >= int(target * elapsed):
                row["status"] = "SESUAI JALUR" if done else "BELUM MULAI"
            else:
                row["status"] = "TERTINGGAL"
            row["note"] = (f"{done}/{target} hasil dipakai (tayang/terbit) · {lulus} lulus QA" if m["room"] in USED_BASED_ROOMS
                           else f"{done}/{target} hasil lulus QA")
        rows.append(row)
    makers_rows = [r for r in rows if r["scope"] == "pic"]
    return {
        "weekStart": week_day,
        "rows": rows,
        "summary": {
            "staff": len(TEAM),
            "done": sum(r["done"] for r in makers_rows),
            "target": sum(r["target"] for r in makers_rows),
            "used": sum(r["used"] for r in makers_rows),
            "rejected": sum(r["rejected"] for r in makers_rows),
            "calls": len(week_usage),
            "onTrack": sum(1 for r in rows if r["status"] in ("TERCAPAI", "SESUAI JALUR")),
            "behind": [r["name"] for r in rows if r["status"] == "TERTINGGAL"],
        },
    }


# ---------- Rekrut & Kelola Staf oleh Kepala Departemen & GM ----------
# Hak penuh Manager & GM: tanpa batas kuota kaku, selama efisien, pembagian tugas jelas, dan hasil kerja lulus QA.
_BASE_CORE_TEAM = copy.deepcopy(TEAM)
CORE_IDS = frozenset(m["id"] for m in TEAM)
HIRE_ID_START = 101
HIRE_LIMIT_PER_DEPT = None
HIRE_LIMIT_TOTAL = None
HIRE_MIN_BACKLOG = 5          # tugas terbuka departemen ...
HIRE_BACKLOG_AGE_SEC = 24 * 3600  # ... yang menunggu lebih dari sehari
HIRE_PROBATION_DAYS = 14      # tanpa satu pun hasil lulus QA dalam masa ini = diberhentikan
HIRE_COLORS = (0x38bdf8, 0x22c55e, 0xf472b6, 0xfb923c, 0x818cf8, 0x2dd4bf)


def backlog_evidence(dept, tasks, now_ts, ts_of):
    """Bukti beban dari taskboard: berapa tugas terbuka departemen yang sudah menunggu lebih dari sehari."""
    ages = []
    for t in tasks or []:
        if str(t.get("dept") or "").upper() != dept or t.get("status") not in RUNNABLE_STATUSES:
            continue
        ts = ts_of(t)
        if ts and now_ts - ts > HIRE_BACKLOG_AGE_SEC:
            ages.append(now_ts - ts)
    oldest_h = int(max(ages) // 3600) if ages else 0
    return {"ok": len(ages) >= HIRE_MIN_BACKLOG, "waiting": len(ages), "oldestHours": oldest_h,
            "summary": f"{len(ages)} tugas {dept} menunggu lebih dari 24 jam (terlama {oldest_h} jam)"}


def hires():
    return [m for m in TEAM if m["id"] not in CORE_IDS]


def hire_room_left(dept):
    extra = hires()
    ok_total = HIRE_LIMIT_TOTAL is None or len(extra) < HIRE_LIMIT_TOTAL
    ok_dept = HIRE_LIMIT_PER_DEPT is None or sum(1 for m in extra if m["room"] == dept) < HIRE_LIMIT_PER_DEPT
    return ok_total and ok_dept


def make_hire(spec, dept, now_ts, taken_ids=()):
    if dept not in DEPT_KEYS:
        raise ValueError("departemen tidak dikenal")
    name = re.sub(r"[^A-Za-z ]", "", str(spec.get("name") or "")).strip()[:24]
    role = str(spec.get("role") or "").strip()[:80]
    job = str(spec.get("job") or "").strip()[:300]
    if not (name and role and job):
        raise ValueError("name, role, dan job wajib diisi")
    if any(m["name"].lower() == name.lower() for m in TEAM):
        raise ValueError(f"nama {name} sudah dipakai staf lain")
    lead = next(m for m in TEAM if m["room"] == dept and m["lead"] and m["id"] != GM_ID)
    kw = [str(k).strip().lower()[:30] for k in (spec.get("kw") or []) if str(k).strip()][:15]
    try:
        target = max(1, min(50, int(spec.get("weeklyTarget") or 1)))
    except (TypeError, ValueError):
        target = 1
    new_id = max([HIRE_ID_START - 1] + [m["id"] for m in TEAM] + [int(i) for i in taken_ids]) + 1
    return {
        "id": new_id, "skill": lead["skill"], "name": name, "room": dept, "lead": False, "role": role, "job": job,
        "output": str(spec.get("output") or "Hasil lulus QA").strip()[:120],
        "kpi": {"scope": "pic", "target": target, "label": f"{role[:40]} lulus QA / minggu"},
        "kw": kw, "shirtColor": HIRE_COLORS[new_id % len(HIRE_COLORS)], "hairColor": 0x1e293b,
        "hiredTs": now_ts, "modelFrom": lead["id"], "reason": str(spec.get("reason") or "").strip()[:300],
    }


def register_hires(active, overrides=None):
    """Pasang staf tambahan yang aktif ke TEAM + terapkan pembaruan jobdesk dari Manager/GM."""
    ov_map = overrides if isinstance(overrides, dict) else {}
    rebuilt = []
    for base_m in _BASE_CORE_TEAM:
        m = copy.deepcopy(base_m)
        ov = ov_map.get(str(m["id"])) or ov_map.get(m["id"])
        if isinstance(ov, dict):
            for k in ("role", "job", "output"):
                if str(ov.get(k) or "").strip():
                    m[k] = str(ov[k]).strip()
            if isinstance(ov.get("kw"), list):
                m["kw"] = [str(x).strip().lower()[:30] for x in ov["kw"] if str(x).strip()][:20]
            if ov.get("weeklyTarget") is not None and m["kpi"]["scope"] != "business":
                try:
                    m["kpi"]["target"] = max(1, min(100, int(ov["weeklyTarget"])))
                except (TypeError, ValueError):
                    pass
        rebuilt.append(m)
    for h in active or []:
        if h.get("id") not in CORE_IDS:
            rebuilt.append(copy.deepcopy(h))
    TEAM[:] = rebuilt
    TEAM_BY_ID.clear()
    TEAM_BY_ID.update({m["id"]: m for m in TEAM})


def idle_hires(hire_list, events, now_ts):
    """Staf tambahan yang melewati masa percobaan tanpa satu pun hasil lulus QA dalam masa itu."""
    window = HIRE_PROBATION_DAYS * 86400
    passed = {e.get("picId") for e in events or [] if e.get("result") == "PASS" and now_ts - float(e.get("ts") or 0) <= window}
    return [h["id"] for h in hire_list
            if h.get("status", "AKTIF") == "AKTIF" and now_ts - float(h.get("hiredTs") or now_ts) >= window and h["id"] not in passed]
