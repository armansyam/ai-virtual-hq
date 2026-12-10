"""Email CS lewat Gmail gratis (stdlib saja).

Alur: klien menulis ke alamat support (mis. support@luxvite.id) -> Cloudflare Email Routing meneruskan ke kotak Gmail ->
HQ membaca lewat IMAP -> tim menyusun balasan -> HQ mengirim lewat SMTP Gmail dengan alamat support sebagai pengirim
(alamat itu harus sudah ditambahkan di Gmail -> Setelan -> Akun -> "Kirim email sebagai").
Masuk memakai App Password Google, bukan kata sandi akun.
"""
import email
import hashlib
import imaplib
import re
import smtplib
import ssl
from email.header import decode_header, make_header
from email.message import EmailMessage
from email.utils import formatdate, getaddresses, make_msgid, parseaddr

IMAP_HOST = "imap.gmail.com"
SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 587
TIMEOUT = 30
MAX_BODY = 6000

_AUTOMATED_SENDER = re.compile(r"(no-?reply|do-?not-?reply|mailer-daemon|postmaster|notifications?@|bounce)", re.I)
# Baris pembuka kutipan email sebelumnya: dipotong agar tim hanya membaca pesan baru klien.
_QUOTE_START = re.compile(r"^(On .+wrote:|Pada .+menulis:|-{2,}\s*Original Message\s*-{2,}|-{2,}\s*Pesan Asli\s*-{2,}|From: .+|Dari: .+)$", re.I)


def _dh(value):
    try:
        return str(make_header(decode_header(value or ""))).strip()
    except Exception:
        return str(value or "").strip()


def _strip_html(html):
    text = re.sub(r"(?is)<(script|style).*?</\1>", " ", html or "")
    text = re.sub(r"(?i)<br\s*/?>|</p>|</div>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"[ \t]+", " ", text)


def _body_text(msg):
    plain, html = None, None
    for part in (msg.walk() if msg.is_multipart() else [msg]):
        if part.get_content_maintype() == "multipart" or part.get("Content-Disposition", "").lower().startswith("attachment"):
            continue
        ctype = part.get_content_type()
        try:
            payload = part.get_payload(decode=True) or b""
            text = payload.decode(part.get_content_charset() or "utf-8", errors="replace")
        except Exception:
            continue
        if ctype == "text/plain" and plain is None:
            plain = text
        elif ctype == "text/html" and html is None:
            html = text
    return plain if plain is not None else _strip_html(html or "")


def _new_part(text):
    out = []
    for line in str(text or "").replace("\r\n", "\n").split("\n"):
        if _QUOTE_START.match(line.strip()) or line.lstrip().startswith(">"):
            break
        out.append(line)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()[:MAX_BODY]


def parse_message(raw):
    msg = email.message_from_bytes(raw)
    name, addr = parseaddr(_dh(msg.get("From")))
    mid = str(msg.get("Message-ID") or "").strip()
    return {
        "id": hashlib.sha1((mid or raw[:400].decode("latin-1", "replace")).encode("utf-8", "replace")).hexdigest()[:12],
        "messageId": mid,
        "references": str(msg.get("References") or "").strip(),
        "fromName": name.strip(),
        "fromAddr": addr.strip().lower(),
        "to": _dh(msg.get("To")),
        # Penerima yang tertulis di email (To, Cc, dan header penerusan): dipakai memastikan email memang untuk alamat support.
        "recipients": sorted({a.lower() for _, a in getaddresses([_dh(msg.get(h)) for h in ("To", "Cc", "X-Original-To", "X-Forwarded-To")
                                                                   if msg.get(h)]) if a}),
        "subject": _dh(msg.get("Subject")) or "(tanpa subjek)",
        "date": str(msg.get("Date") or ""),
        "body": _new_part(_body_text(msg)),
        "autoSubmitted": str(msg.get("Auto-Submitted") or "").strip().lower(),
        "precedence": str(msg.get("Precedence") or "").strip().lower(),
        "listUnsubscribe": bool(msg.get("List-Unsubscribe")),
    }


def addressed_to(parsed, address):
    """True hanya bila alamat support tercantum sebagai penerima. Kotak Gmail juga menerima email lain yang tidak boleh dibalas tim."""
    return str(address or "").strip().lower() in (parsed.get("recipients") or [])


def is_automated(parsed, own_addresses=()):
    """Email otomatis (balasan otomatis, buletin, notifikasi, pantulan) dan email dari alamat kita sendiri tidak dibalas."""
    addr = parsed.get("fromAddr") or ""
    if not addr or addr in {a.lower() for a in own_addresses}:
        return True
    if parsed.get("autoSubmitted") not in ("", "no") or parsed.get("precedence") in ("bulk", "list", "junk", "auto_reply"):
        return True
    return bool(parsed.get("listUnsubscribe")) or bool(_AUTOMATED_SENDER.search(addr))


def _imap(user, password):
    conn = imaplib.IMAP4_SSL(IMAP_HOST, timeout=TIMEOUT)
    conn.login(user, password.replace(" ", ""))
    return conn


def fetch_unseen(user, password, support_address, limit=10):
    """Email belum dibaca yang ditujukan ke alamat support. Tidak menandai terbaca: itu dilakukan mark_seen setelah tersimpan."""
    conn = _imap(user, password)
    try:
        conn.select("INBOX")
        typ, data = conn.uid("SEARCH", "X-GM-RAW", f'"to:{support_address} is:unread"')
        if typ != "OK":
            typ, data = conn.uid("SEARCH", None, "UNSEEN", "TO", support_address)
        uids = (data[0] or b"").split()[-limit:] if typ == "OK" and data else []
        out = []
        for uid in uids:
            typ, msg_data = conn.uid("FETCH", uid, "(BODY.PEEK[])")
            raw = next((part[1] for part in msg_data or [] if isinstance(part, tuple)), None)
            if typ == "OK" and raw:
                out.append((uid.decode(), parse_message(raw)))
        return out
    finally:
        try:
            conn.logout()
        except Exception:
            pass


def mark_seen(user, password, uids):
    if not uids:
        return
    conn = _imap(user, password)
    try:
        conn.select("INBOX")
        conn.uid("STORE", ",".join(uids), "+FLAGS", "(\\Seen)")
    finally:
        try:
            conn.logout()
        except Exception:
            pass


def build_reply(from_addr, from_name, to_addr, subject, body, in_reply_to, references):
    m = EmailMessage()
    m["From"] = f"{from_name} <{from_addr}>"
    m["To"] = to_addr
    m["Reply-To"] = from_addr
    m["Subject"] = subject if re.match(r"(?i)^re:", subject or "") else f"Re: {subject}"
    if in_reply_to:
        m["In-Reply-To"] = in_reply_to
        m["References"] = f"{references} {in_reply_to}".strip()
    m["Date"] = formatdate(localtime=True)
    m["Message-ID"] = make_msgid(domain=from_addr.split("@")[-1])
    m.set_content(body)
    return m


def send_reply(user, password, msg):
    with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=TIMEOUT) as s:
        s.starttls(context=ssl.create_default_context())
        s.login(user, password.replace(" ", ""))
        s.send_message(msg)
    return msg["Message-ID"]


def check_login(user, password):
    """(ok, pesan): coba masuk IMAP dan SMTP Gmail dengan App Password."""
    try:
        _imap(user, password).logout()
    except imaplib.IMAP4.error as e:
        return False, f"Gmail menolak masuk (IMAP): {e}. Pastikan memakai App Password, bukan kata sandi akun."
    except Exception as e:
        return False, f"Tidak bisa terhubung ke Gmail (IMAP): {e}"
    try:
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=TIMEOUT) as s:
            s.starttls(context=ssl.create_default_context())
            s.login(user, password.replace(" ", ""))
    except smtplib.SMTPAuthenticationError:
        return False, "Gmail menolak masuk (SMTP). Pastikan memakai App Password."
    except Exception as e:
        return False, f"Tidak bisa terhubung ke Gmail (SMTP): {e}"
    return True, "Tersambung: Gmail bisa dibaca dan dipakai mengirim."
