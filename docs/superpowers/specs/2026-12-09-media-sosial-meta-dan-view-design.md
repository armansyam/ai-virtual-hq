# Rancangan: Koneksi Media Sosial (Meta dulu) + Alat Lihat Visual

Tanggal: 9 Des 2026 · Disetujui CEO di obrolan ("Ya lengkapilah semuanya")

## Tujuan dan alasannya
Karyawan AI menerbitkan konten sendiri, membaca statistik engagement, memantau kompetitor, dan **melihat visual** (postingan IG,
halaman undangan digital publik). Dengan itu tim bisa menemukan strategi engagement yang tepat dan tim Themes punya referensi visual
nyata. Saat ini posting manual oleh CEO, statistik ditempel tangan, dan riset tema hanya berupa teks dari pencarian web.

## Sasaran
- Bagian **Media Sosial** di Pengaturan. Meta (Instagram, Facebook Page, Threads) aktif. TikTok, YouTube, dan "lewat MCP (Postiz, dll.)"
  tampil sebagai *segera* supaya bisa ditambah tanpa merombak.
- Alat karyawan: `social.publish`, `social.insights`, `social.competitor`, `social.hashtag`, `social.comments`, dan alat umum `view`.
- Statistik dan pantauan kompetitor ditarik otomatis, lalu diringkas ke memori Social.
- Papan referensi riset (gambar kecil + tautan sumber) untuk Themes dan Social.
- Kritik visual Senna tetap jalan saat kuota Antigravity CLI habis (lewat model API/combo).

## Bukan sasaran (sekarang)
- TikTok, YouTube, Postiz/MCP: server homelab belum di-upgrade. Pengaturannya hanya disiapkan.
- Meta Ad Library: perlu verifikasi identitas Meta.
- Mendaftarkan akun developer atau membuat app Meta: itu tindakan CEO.

## Anti-sasaran (gagal walau "jalan")
- Memposting konten yang belum lulus pemeriksaan Senna, atau melebihi batas harian.
- Menampilkan token atau secret di browser, log, atau obrolan.
- Mengarang deskripsi visual saat model tidak bisa melihat gambar.
- Menyalin desain kompetitor. Referensi hanya dipelajari, sesuai aturan tema yang sudah ada.
- Membuka halaman yang butuh login atau menembus proteksi.

## Batasan
- Jalur **Instagram API with Facebook Login** (Page sudah tertaut ke @luxvite.id). Business Discovery dan Hashtag Search hanya ada di
  jalur ini. Threads memakai token terpisah (graph.threads.net) dari app yang sama.
- Meta mengambil media dari **URL HTTPS publik**. HQ masih di Mac, jadi publish menolak dengan pesan jelas sampai kolom
  "URL publik media" terisi. Insights, kompetitor, hashtag, dan komentar tidak butuh ini.
- Hashtag Search: maksimal 30 hashtag unik per 7 hari. Server mencatat pemakaian dan menolak bila habis.
- Batas IG API: 50 posting/24 jam per akun. Batas internal default: 3/hari per platform (bisa diubah).
- Token Page/IG dan Threads berumur sekitar 60 hari. Server memperbarui token otomatis sebelum kedaluwarsa bila didukung, dan menandai di
  Pengaturan bila perlu sambung ulang.
- Model staf berasal dari pengaturan pengguna (model utama + combo `ams-hermes`). Alat `view` mengirim gambar lewat jalur model staf
  yang sudah ada. Model atau fallback tidak boleh diubah.

## Pendekatan yang dipertimbangkan
1. **Sambungan langsung ke API resmi (dipilih untuk Meta).** Gratis, tanpa server tambahan, cocok dengan pola alat karyawan.
2. **Postiz self-host + MCP bawaan.** Satu aplikasi untuk 30-an platform, tetapi butuh database + Redis. Server homelab belum mampu.
   Disiapkan sebagai opsi "lewat MCP" di Pengaturan.
3. **MCP per platform** (meta-mcp-server, MCP TikTok). Banyak server kecil dan kualitas bervariasi. Ditunda bersama opsi 2.

CEO memilih: Meta dulu lewat sambungan langsung. MCP nanti setelah server di-upgrade.

## Bentuk yang diputuskan

### Penyimpanan
- `config/social_config.json` (di luar git, tidak dikirim mentah ke browser) berisi:
  - `meta`: `appId`, `appSecret`, `pageId`, `pageName`, `pageToken`, `igUserId`, `igUsername`, `threadsUserId`, `threadsUsername`,
    `threadsToken`, `tokenExpiresAt` per token
  - `mediaPublicBaseUrl`, `dailyLimit`
  - `competitors` (daftar username), `firstPostApproved` per platform
  - `hashtagLog` (hashtag + waktu), `postLog` (waktu + platform + id + permalink)
- API ke browser hanya mengirim versi tersamar: status, nama akun, tanggal kedaluwarsa, dan 4 karakter terakhir token.

### Server (modul baru `hq_social.py`, dipanggil dari `server.py`)
- **Klien Graph API** (urllib, versi API dalam satu konstanta):
  - `meta_test_connection()`
  - `meta_exchange_long_lived(user_token)`: tukar ke token 60 hari, ambil Page + IG terkait
  - `ig_publish(item)`: gambar/carousel/Reels lewat container, polling status untuk video, lalu media_publish
  - `fb_publish(item)` dan `threads_publish(item)`
  - `ig_insights(media_id)`, `ig_account_insights()`
  - `ig_business_discovery(username)`, `ig_hashtag(tag)`
  - `ig_comments(media_id)`, `ig_mentions()`
- **URL publik media:** `mediaPublicBaseUrl + path relatif konten`. Mengunggah media ke host publik ada di luar cakupan ini. CEO
  menyediakan host (R2/tunnel) yang menyajikan folder `content-queue/`.
- **Alat karyawan** (`source:"social"` dan `source:"view"` di loop alat, plus baris katalog alat):
  - `social.publish {"queueId","platform"}`: hanya untuk item `SIAP_POSTING` dengan `qa` lulus (PASS), batas harian belum tercapai,
    dan platform tersambung. Postingan pertama per platform masuk antrean ACC CEO (`kind:"SOCIAL_PUBLISH"`), yang dieksekusi oleh
    `_execute_approved_agent_action`. Setelah sukses: status item `POSTED`, simpan `permalink` dan id media, catat ke `postLog`.
  - `social.insights {"platform","limit"}`: statistik postingan sendiri terbaru.
  - `social.competitor {"username"}`: profil + 12 postingan terakhir lewat Business Discovery.
  - `social.hashtag {"tag","kind":"top|recent"}`
  - `social.comments {"platform","limit"}`: membaca saja. Membalas komentar tidak ada di versi ini.
  - `view {"url"}` atau `{"urls":[...]}` (maks. 6 per giliran):
    - URL gambar: unduh (maks. 8 MB, hanya http/https, tolak IP lokal/privat)
    - URL halaman: potret HP 390×844 (3 layar) dan desktop 1366×900 (1 layar) dengan Chrome tanpa layar yang sudah dipakai kritik tema
    - Gambar dikirim ke model staf itu sebagai lampiran, lalu model menulis catatan visual (komposisi, palet, tipografi, ornamen/adat,
      struktur bagian, fitur yang terlihat).
    - Bila jawaban menunjukkan model tidak bisa melihat, alat melapor "model saat ini tidak bisa melihat gambar".
    - Gambar kecil (lebar 480 px, JPEG) disimpan ke `memory/riset/referensi/AAAAMMDD-<slug>.jpg` bersama catatan `.md` berisi tautan
      sumber. Ini papan referensi internal.
- **Kritik visual Senna:** bila Antigravity CLI kena kuota, `critique_visual` memakai model Senna sendiri (utama/combo) dengan lampiran gambar.
- **Otomatis harian** (di autopilot yang sudah ada, sekali per hari kerja, hanya bila Meta tersambung):
  - tarik insights 25 postingan terakhir + akun
  - Business Discovery tiap username di daftar pantauan, mingguan
  - tulis ringkasan ke `memory/DEPT-SOCIAL.md` bagian "Performa & Kompetitor": 5 postingan terbaik/terburuk menurut engagement rate,
    format dan jam, temuan kompetitor
- **Endpoint baru** (wajib login seperti endpoint pengaturan lain):
  - `GET /api/social/status`
  - `POST /api/social/meta/save` (appId/secret/token pengguna, ditukar ke token Page jangka panjang)
  - `POST /api/social/test`
  - `POST /api/social/settings` (URL media, batas harian, daftar kompetitor)

### UI
- Di modal Pengaturan, kartu baru **"Media Sosial"** setelah bagian Koneksi API:
  - Kartu Meta: input App ID, App Secret, token pengguna (dari Graph API Explorer, dengan langkah singkat), tombol **Simpan & Sambung**,
    baris status IG/FB/Threads dengan tombol **Uji**
  - kolom URL publik media, batas harian, textarea daftar kompetitor
  - baris abu-abu: TikTok · YouTube · Lewat MCP (Postiz) — segera
- Kartu antrean konten yang berstatus POSTED menampilkan tautan postingan.

## Diserahkan ke pembuat
- Bentuk persis pesan error dan teks bantu di UI (bahasa Indonesia, singkat).
- Struktur internal `hq_social.py` dan nama fungsi selain yang disebut di atas.
- Pembulatan metrik dan rumus engagement rate: (like + komentar + simpan + share) / jangkauan; bila jangkauan tidak ada, gunakan
  pengikut.

## Keputusan yang diambil pembuat (untuk dicek CEO)
- Batas default 3 posting/hari per platform. Membalas komentar belum ada di versi ini.
- Token pengguna ditempel manual dari Graph API Explorer, lalu ditukar server ke token Page jangka panjang. Alur login OAuth penuh
  butuh HQ punya alamat publik, jadi ditunda.
- Media publik disediakan CEO (R2/tunnel). Server tidak mengunggah ke layanan luar.
- Semua alat diuji dengan klien Graph palsu. Uji nyata menunggu app Meta dibuat CEO.
