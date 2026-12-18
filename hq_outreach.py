"""Email perkenalan ke calon mitra: aturan anti-spam yang diputuskan HQ, bukan model. Pengiriman selalu menunggu CEO.

- alamat harus tertulis di halaman publik yang disebut sebagai sumber (tidak boleh ditebak atau dikarang);
- satu alamat hanya sekali, selamanya (kecuali usulannya hangus atau gagal terkirim);
- paling banyak DAILY_LIMIT terkirim per hari dan PENDING_LIMIT usulan menunggu;
- tautan di isi hanya ke luxvite.id, dan HQ yang menambahkan cara berhenti dihubungi.
"""
import html
import re
from urllib.parse import urlsplit

DAILY_LIMIT = 5
PENDING_LIMIT = 5
SUBJECT_MAX = 120
BODY_MIN, BODY_MAX = 120, 1800
OWN_DOMAIN = "luxvite.id"
RETRYABLE = ("HANGUS", "GAGAL")

_ADDRESS = re.compile(r"^[a-z0-9._%+-]+@[a-z0-9-]+(\.[a-z0-9-]+)+$")
_AUTOMATED = re.compile(r"(no-?reply|do-?not-?reply|mailer-daemon|postmaster|notifications?@|bounce|abuse@|privacy@)")
_LINK = re.compile(r"(?:https?://|www\.)[^\s<>()\"']+", re.I)
OPT_OUT = "Bila tidak ingin dihubungi lagi, cukup balas 'berhenti'. Kami tidak akan mengirim email perkenalan kedua."


def _own(host):
    return host == OWN_DOMAIN or host.endswith("." + OWN_DOMAIN)


def check_proposal(spec, records):
    """(usulan bersih, "") atau (None, alasan penolakan)."""
    to = str(spec.get("to") or "").strip().lower()
    name = " ".join(str(spec.get("name") or "").split())[:80]
    subject = " ".join(str(spec.get("subject") or "").split())
    body = str(spec.get("body") or "").strip()
    source = str(spec.get("sourceUrl") or "").strip()
    if not _ADDRESS.match(to) or _AUTOMATED.search(to):
        return None, "alamat email tidak valid atau alamat otomatis (noreply dan sejenisnya)."
    if _own(to.split("@")[1]):
        return None, "alamat luxvite.id sendiri bukan calon mitra."
    if urlsplit(source).scheme not in ("http", "https"):
        return None, "sourceUrl wajib: halaman publik milik calon mitra yang mencantumkan alamat itu."
    if not name or not subject or len(subject) > SUBJECT_MAX:
        return None, f"name dan subject wajib (subject maksimal {SUBJECT_MAX} karakter)."
    if not BODY_MIN <= len(body) <= BODY_MAX:
        return None, f"isi email harus {BODY_MIN}-{BODY_MAX} karakter."
    for link in _LINK.findall(body):
        host = urlsplit(link if "://" in link else "https://" + link).hostname or ""
        if not _own(host.rstrip(".")):
            return None, f"tautan di isi hanya boleh ke {OWN_DOMAIN}: {link[:80]}"
    if any(r.get("to") == to and r.get("status") not in RETRYABLE for r in records.values()):
        return None, "alamat ini sudah pernah diusulkan atau dihubungi; satu calon mitra hanya sekali."
    if sum(1 for r in records.values() if r.get("status") == "MENUNGGU_CEO") >= PENDING_LIMIT:
        return None, f"sudah {PENDING_LIMIT} usulan menunggu keputusan CEO; tunggu dulu."
    return {"to": to, "name": name, "subject": subject, "body": body, "sourceUrl": source}, ""


def address_on_page(address, page_source):
    """Alamat tertulis utuh di sumber halaman (termasuk mailto: dan entitas HTML)."""
    text = html.unescape(str(page_source or "")).lower().replace("%40", "@")
    return bool(re.search(r"(?<![a-z0-9._%+-])" + re.escape(address.lower()) + r"(?![a-z0-9-]|\.[a-z0-9])", text))


def full_body(body):
    return f"{body.rstrip()}\n\n{OPT_OUT}"


def sent_today(records, today):
    return sum(1 for r in records.values() if r.get("status") == "TERKIRIM" and str(r.get("sentAt") or "").startswith(today))
