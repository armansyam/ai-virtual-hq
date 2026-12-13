# Pengajuan App Review Meta — izin DM Instagram (`instagram_manage_messages`)

App: **luxenary.id** (ID 1154827870288865), milik portofolio bisnis **luxvite.id**. Status app: Aktif (live).
Tujuan: menaikkan `instagram_manage_messages` dari "Siap untuk pengujian" (akses standar) ke **akses lanjutan**, supaya HQ bisa membaca dan membalas DM dari pelanggan umum.

Hasil cek 10 Des 2026:

| Syarat | Status |
|---|---|
| Izin ditambahkan ke use case "Kelola pesan & konten di Instagram" | ✅ sudah (ditambahkan hari ini) |
| URL Kebijakan Privasi (luxvite.id/privacy) | ⚠️ ada, tapi belum menyebut DM Instagram/Facebook dan email CS → tambahkan bagian di langkah 2 |
| URL Ketentuan Layanan (luxvite.id/terms) | ✅ ada |
| Verifikasi bisnis luxvite.id | ❌ belum ("Memenuhi syarat untuk verifikasi") → langkah 1 |
| Kategori app | ⚠️ belum dipilih → pilih "Bisnis dan Halaman" |
| Tombol "Sambungkan dengan Facebook" di HQ | ✅ sudah ada (10 Des): Pengaturan → Media Sosial → bagian 1 |

---

## Langkah 1 — Verifikasi bisnis (dikerjakan Anda, sekali)
Meta Business Suite → Pengaturan (portofolio **luxvite.id**) → Pusat Keamanan → Verifikasi Bisnis → **Mulai verifikasi**.
Siapkan: nama usaha sesuai dokumen legal (NIB/OSS atau akta), alamat, nomor telepon, dan domain **luxvite.id** (verifikasi domain lewat DNS TXT di Cloudflare atau lewat email @luxvite.id). Biasanya selesai 1–5 hari kerja.

## Langkah 2 — Tambahkan bagian ini ke luxvite.id/privacy
Sisipkan sebelum bagian "Pertanyaan & Kontak Privasi" (nomor bagian disesuaikan):

> **Pesan Layanan Pelanggan (Instagram, Facebook, dan Email)**
> Saat Anda mengirim pesan langsung (DM) ke akun Instagram atau Halaman Facebook Luxvite, atau mengirim email ke support@luxvite.id, kami menerima nama pengguna/nama Anda, isi pesan, dan waktu pengiriman melalui layanan resmi Meta dan Google. Data ini hanya dipakai untuk membalas pertanyaan Anda dan, bila Anda mengikuti promo, untuk mengirim kode diskon. Balasan disusun dengan bantuan sistem otomatis kami dan diperiksa sebelum dikirim. Kami tidak menjual atau membagikan pesan Anda kepada pihak lain, dan tidak memakainya untuk iklan. Riwayat pesan hanya disimpan selama diperlukan untuk melayani Anda.
> **Penghapusan data:** Anda dapat meminta penghapusan riwayat pesan dan data terkait kapan saja dengan mengirim email ke support@luxvite.id berjudul "Hapus Data". Permintaan diproses paling lambat 7 hari kerja.

Lalu di Pengaturan app → Dasar, isi **URL Petunjuk Penghapusan Data Pengguna** = `https://luxvite.id/privacy` (bagian Penghapusan data), dan **Kategori** = Bisnis dan Halaman.

## Langkah 3 — Masukkan izin ke Tinjauan Aplikasi
developers.facebook.com → app luxenary.id → Kasus penggunaan → "Kelola pesan & konten di Instagram" → Sesuaikan → baris **instagram_manage_messages** → Tindakan → **Tambahkan ke Tinjauan Aplikasi**. Lalu buka menu **Tinjauan Aplikasi** → isi formulir dengan teks di langkah 4 → unggah video (langkah 5) → **Kirim untuk ditinjau**.

## Langkah 4 — Teks formulir (tempel apa adanya, dalam bahasa Inggris)

**How will your app use instagram_manage_messages?**
> Luxvite (luxvite.id) is a digital wedding-invitation business in Indonesia. This app is our internal customer-service tool and is used only by our own business on our own Instagram professional account (@luxvite.id), which is connected to our Facebook Page "Luxvite.id".
> We use instagram_manage_messages to (1) read Direct messages that customers send to @luxvite.id — questions about packages, prices, invitation setup, and order status — and (2) send a reply to that same customer within Meta's 24-hour standard messaging window.
> Each incoming message is shown to our support staff together with the customer's order data from our own system. A draft reply is prepared, checked by a supervisor, and only then sent through the Instagram Messaging API. Replies are always sent only to the person who wrote to us; we never send unsolicited or bulk messages, and we never message anyone outside the 24-hour window.
> Message content is used only to answer the customer. It is not sold, shared, or used for advertising, and it is deleted on request (see our privacy policy at https://luxvite.id/privacy).

**Why is this permission necessary / what would break without it?**
> Without this permission we cannot see or answer customer Direct messages from our tool, so customers who contact us on Instagram would wait for a manual reply in the Instagram app. The permission is the only way for our support tool to read incoming Instagram Direct messages for our own account and reply to them.

**Platform / testing instructions for the reviewer**
> 1. Our app is an internal tool used by our own staff; it is not offered to the public. The screencast shows the full flow end to end.
> 2. In the screencast: we sign in with our Facebook account, grant instagram_manage_messages for the Page "Luxvite.id" and its Instagram account @luxvite.id, then a test customer sends a Direct message to @luxvite.id, the message appears in our support tool, a reply is prepared and approved, and the reply arrives in the customer's Instagram app.
> 3. Messages are only sent as responses within 24 hours of the customer's last message (messaging_type RESPONSE).

## Langkah 5 — Naskah video (rekam layar 1–3 menit, tanpa suara pun boleh)
Rekam dengan QuickTime (File → Rekaman Layar Baru). Tampilkan bahasa antarmuka Inggris bila bisa (Meta menyarankan), atau beri teks penjelasan singkat di video.

1. **Buka HQ** (`https://media.ammang.my.id`) dan masuk.
2. **Login dan pemberian izin:** tunjukkan proses menyambungkan Facebook, yaitu dialog Facebook yang meminta izin, dengan *instagram_manage_messages* terlihat dan disetujui untuk Page Luxvite.id dan @luxvite.id. *(Bagian inilah yang butuh tombol "Login dengan Facebook" di HQ, lihat catatan di bawah.)*
3. **Pelanggan mengirim DM:** di HP (akun Instagram lain), kirim DM ke @luxvite.id, misalnya "Hi, how much is the premium package?".
4. **DM muncul di HQ:** buka Pengaturan → Media Sosial → kartu Customer Service (menunggu dibalas: 1), lalu Taskboard → tugas "Balas DM Instagram: …".
5. **Balasan disusun dan diperiksa:** tunjukkan obrolan departemen ADMIN, yaitu Putri menyusun balasan, Raka memeriksa, lalu muncul "[DM TERKIRIM]".
6. **Balasan diterima:** tunjukkan HP pelanggan yang menerima balasan di Instagram.

Catatan: selama izin masih akses standar, DM yang terbaca hanya dari akun yang punya peran di app. Untuk rekaman, kirim DM dari akun Instagram pribadi yang tertaut ke akun Facebook admin app (Pusat Akun Meta). Kalau DM tetap tidak muncul, Meta menerima rekaman yang menunjukkan alur sampai pemberian izin, ditambah penjelasan tertulis di formulir.

## Catatan: tombol "Sambungkan dengan Facebook" di HQ (sudah ada)
Tombol ini memakai konfigurasi Facebook Login for Business **"HQ Luxvite"** (ID 1947450976246331) dan callback `https://media.ammang.my.id/oauth/meta/callback`. Untuk langkah 2 video: klik tombol itu, rekam dialog Facebook (klik **Edit pengaturan** supaya daftar izin dan Page/akun IG terlihat), lalu Lanjutkan. HQ kembali sendiri dan menampilkan "Facebook tersambung".

## Setelah disetujui
Tidak ada yang perlu diubah di HQ. Begitu Meta menyetujui akses lanjutan, sambung ulang token sekali (atau pakai tombol login). HQ langsung membaca DM pelanggan tiap 3 menit, membuat tugas untuk CS, dan mengirim balasan yang lolos pemeriksaan.
