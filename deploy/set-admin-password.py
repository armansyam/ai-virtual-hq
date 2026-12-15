#!/usr/bin/env python3
"""Ganti username/kata sandi admin HQ tanpa mengetik kata sandi di baris perintah.

HQ belum punya fitur ganti kata sandi di UI. Skrip ini menulis config/admin_auth.json
dengan format yang sama seperti server.py (PBKDF2-SHA256, 200.000 iterasi).

Pemakaian (di server, tidak perlu restart HQ):
    python3 set-admin-password.py /opt/Karyawan-Luxvite/config

Kata sandi diminta lewat prompt (tidak tampil, tidak masuk riwayat shell).
File lama dicadangkan di samping berkas dengan akhiran .bak-<waktu>.
"""
import getpass
import hashlib
import json
import os
import secrets
import shutil
import sys
import time

ITERATIONS = 200000
MIN_LEN = 12


def make_hash(plain, iterations=ITERATIONS):
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", plain.encode("utf-8"), salt.encode("utf-8"), iterations)
    return f"pbkdf2_sha256${iterations}${salt}${dk.hex()}"


def main(argv):
    if len(argv) != 2:
        print(__doc__)
        return 2
    cfg_dir = argv[1]
    path = os.path.join(cfg_dir, "admin_auth.json")
    if not os.path.isdir(cfg_dir):
        print(f"Folder tidak ada: {cfg_dir}")
        return 1
    old_user = ""
    if os.path.exists(path):
        try:
            old_user = str(json.load(open(path, encoding="utf-8")).get("username") or "")
        except Exception:
            pass
    user = input(f"Username [{old_user or 'ceo'}]: ").strip() or old_user or "ceo"
    p1 = getpass.getpass("Kata sandi baru: ")
    p2 = getpass.getpass("Ulangi kata sandi: ")
    if p1 != p2:
        print("Tidak sama. Tidak ada yang diubah.")
        return 1
    if len(p1) < MIN_LEN:
        print(f"Minimal {MIN_LEN} karakter. Tidak ada yang diubah.")
        return 1
    if os.path.exists(path):
        shutil.copy2(path, f"{path}.bak-{int(time.time())}")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        json.dump({"username": user, "passwordHash": make_hash(p1),
                   "updatedAt": now, "passwordChangedAt": now}, f, indent=2)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)
    print(f"Selesai. Username: {user}. Kata sandi baru berlaku di login berikutnya. "
          "Semua perangkat yang sedang login otomatis keluar (versi HQ yang memuat sidik jari akun); tanggal ganti tercatat di Pengaturan > Akun Login.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
