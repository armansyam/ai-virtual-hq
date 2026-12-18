# Resep tema Luxvite: urutan kerja dan cara lolos pemeriksaan

Resep ini dibuat dari ratusan percobaan tema yang gagal. Ikuti urutannya. Kebanyakan kegagalan bukan karena desain jelek,
tetapi karena aturan teknis yang terlewat.

## A. Urutan kerja (giliran pertama)

1. **Mulai dari salinan blueprint.html.** Salin seluruhnya menjadi master.html, lalu ubah CSS dan markup-nya.
   Jangan menulis dari nol: skrip runtime, id, token `{{...}}`, dan `data-lux-field` ikut terbawa dan tidak hilang.
2. **Palet dulu.** Ubah nilai warna di blok `:root` saja (--bg-dark, --primary, --accent, dst.). Di luar `:root` hanya
   `var(--...)` atau `color-mix(in srgb, var(--...) X%, transparent)`. Tidak ada #hex, rgb(), hsl() di luar `:root`.
3. **Font.** Pilih 1 font judul + 1 font isi dari daftar di KONTRAK.md. Atur skala judul yang tegas (judul seksi besar, label kecil).
4. **Rombak seksi satu per satu** memakai tabel di bagian C. Setiap seksi wajib punya tata letak sendiri.
5. **Ornamen.** 2–4 ornamen kunci saja (lihat KONTRAK butir 4). Ornamen dipakai sebagai aksen, bukan menutupi foto.
6. **Periksa sendiri** dengan daftar di bagian D sebelum menyatakan selesai.

## B. Tiga kesalahan yang paling sering membuat tema gagal

1. **Seksi masih bergaya bawaan blueprint** (terjadi >300 kali). Mengganti warna dan font TIDAK cukup: sistem mengukur
   bentuk, bukan warna. Lihat bagian C.
2. **Token foto hilang:** `{{landingCoverUrl}}`, `{{landingCoverDesktopUrl}}`, `{{sidebarPhotoUrl}}`. Ini slot foto klien.
   Saat merombak sampul atau panel kiri desktop, token ini WAJIB tetap dipakai sebagai `background`/`background-image`
   (boleh ditumpuk dengan gradien atau ornamen di lapisan lain). Contoh aman:
   ```css
   .cover-overlay { background: linear-gradient(180deg, color-mix(in srgb, var(--overlay) 30%, transparent), color-mix(in srgb, var(--overlay) 80%, transparent)), url('{{landingCoverUrl}}') center/cover no-repeat; }
   ```
3. **Warna mati di luar `:root`.** Semua warna lewat `var(--...)`.

## C. Cara sistem menilai "masih bawaan" dan cara merombaknya

Untuk setiap seksi, sistem mencatat bentuk tiap elemen: tag, display, arah flex, **perataan teks**, position, **jumlah kolom grid**,
gaya garis tepi, **radius sudut**, bayangan, gambar latar, **ukuran huruf**, miring/tegak, huruf kapital, jarak huruf,
**writing-mode**, clip-path, dan **lebar relatif terhadap seksi**. Bila ≥70% elemen seksi sama persis dengan blueprint, seksi ditolak.

Artinya: rombak **tata letak** seksi, bukan hanya warnanya. Pola yang terbukti berbeda dari blueprint:

- **Perataan**: blueprint hampir selalu rata tengah. Pakai rata kiri/kanan, atau komposisi asimetris.
- **Kolom**: blueprint 1 kolom. Pakai `display:grid` 2 kolom (nomor besar | isi), atau baris horizontal `scroll-snap`.
- **Lebar**: blueprint memakai lebar ±90%. Pakai kartu sempit bertumpuk miring, atau blok penuh tepi ke tepi.
- **Skala huruf**: kontras tegas antara judul besar dan label kecil. Ukuran tetap memakai rumus diskala di bagian F
  (batas minimum kecil, batas maksimum = ukuran desktop), bukan angka besar yang mati.
- **Bentuk**: sudut tajam vs pil, bingkai ganda, `clip-path` (lengkung, potongan miring), `writing-mode: vertical-rl` untuk label samping.

Contoh per seksi (sesuaikan dengan brief):
- **Kisah (#story)**: timeline vertikal dengan garis di kiri dan nomor bab besar, atau film strip horizontal `scroll-snap`.
- **Hitung mundur (#countdown)**: angka raksasa berjajar dengan label vertikal, bukan 4 kotak berbingkai.
- **Acara (#events)**: grid 2 kolom (tanggal besar | detail), tombol peta & kalender rata kiri.
- **Galeri (#moments)**: mosaik grid dengan ukuran tak sama, bukan grid kotak seragam.
- **Hadiah (#gift)**: kartu rekening seperti kartu fisik miring bertumpuk, atau daftar bergaris tipis tanpa kartu.
- **RSVP (#rsvp)**: formulir dengan garis bawah saja (tanpa kotak), judul samping.

Seksi `kisah/acara/galeri/hadiah/ucapan` diisi engine dengan kelas tetap; rombak lewat CSS kelas itu (daftarnya di bagian E).

## D. Daftar periksa sebelum selesai

- [ ] `master.html` masih memuat semua token di KONTRAK butir 7 (cek dengan Grep `{{landingCoverUrl}}` dst.).
- [ ] Semua id di KONTRAK butir 6 dan semua `data-lux-field` butir 8 masih ada.
- [ ] Semua `<script>` blueprint masih ada dan tidak diubah.
- [ ] Tidak ada #hex/rgb()/hsl() di luar `:root`.
- [ ] Tiap seksi di bagian E berbeda bentuk dari ciri bawaannya (perataan, kolom, lebar, atau skala huruf).
- [ ] Tidak ada URL luar, @import, atau CDN.
- [ ] Semua butir "Wajib sama" di bagian F terpenuhi (sampul satu layar, huruf diskala, `--lux-name-fit`).

## F. Boleh beda, wajib sama

Tema di folder `referensi/` adalah master katalog yang sudah terbukti di undangan klien. Pisahkan dua hal ini:

**Boleh (dan harus) beda dari tema katalog:** palet, pasangan font, tata letak tiap seksi, bentuk kartu, ornamen, gerak.

**Wajib sama (teknik, ambil dari referensi/ dan blueprint, jangan dibuang saat merombak):**

1. **Sampul tepat satu layar, tidak bisa di-scroll.** Diperiksa otomatis di 360x640, 375x667, 390x660 (iPhone di browser,
   bilah alamat sudah memotong layar), 430x932, dan desktop 1366x768. Tinggi HP yang dipakai adalah area yang TERLIHAT.
   - Wadah sampul: `height: 100vh; height: 100svh; max-height: 100svh; overflow: hidden;` dengan
     `display: flex; flex-direction: column;` (svh = tinggi saat bilah browser tampil, aman untuk semua HP).
   - Urutan menyusut di layar pendek: **foto dulu**, lalu jarak, lalu huruf. Foto mengisi sisa ruang:
     `flex: 1 1 auto; min-height: 0;` (atau tinggi `clamp(120px, 34svh, 420px)`), bukan tinggi tetap atau `aspect-ratio`
     yang dihitung dari lebar saja.
   - Jarak antarblok diskala tinggi layar: `margin: clamp(6px, 2svh, 22px) 0;`.
   - Yang SELALU terlihat: nama, tanggal, nama tamu, tombol Buka Undangan. Yang boleh hilang di layar pendek:
     ```css
     @media (max-height: 700px) { .cover-subtitle, .cover-ornament-extra { display: none; } }
     ```
   - Desktop (≥ 900px): sampul berada di panel kanan 460px; kembalikan ukuran huruf desktop lewat `@media (min-width: 600px)`.

2. **Ukuran huruf tampilan diskala, bukan angka mati** (lengkapnya di PANDUAN-TEKS.md). Nama, judul, angka besar
   (≥ 20px) memakai rumus yang mengikuti lebar DAN tinggi layar, dengan batas minimum kecil:
   ```css
   .cover-names {
     font-size: calc(clamp(1.7rem, min(11.4vw - 6px, 7.2svh), 3.6rem) * var(--lux-name-fit, 1));
     line-height: 1.05;   /* tanpa satuan, ikut mengecil bersama huruf */
   }
   ```
   - Di HP, huruf paling besar 10% lebar layar (39px di 390px). Jangan `clamp(3.5rem, 15vw, 4rem)`: minimumnya
     56px untuk semua HP, itu angka mati dan membuat sampul meluber.
   - Ukuran yang sama persis di 360px dan 430px dianggap angka mati dan GAGAL.
   - Jangan menimpa ukuran nama dengan `@media (max-width: ...)`; rumus di atas sudah menangani HP kecil.

3. **Faktor panjang nama dari engine.** Elemen yang berisi kedua nama / `{{mainName}}` / `{{eventTitle}}` dikali
   `var(--lux-name-fit, 1)`; satu nama dikali `var(--lux-name-fit-single, 1)`. Semua tema katalog memakainya, sehingga
   nama panjang ("Muhammad Rizky & Nurul Aisyah") otomatis mengecil dan tidak merusak sampul.

4. Token warna di `:root`, slot foto klien (bagian B), skrip blueprint, id dan `data-lux-field`: sama seperti blueprint.

## E. Ciri bawaan blueprint per seksi (dari render terakhir)

Bagian ini dibuat otomatis oleh HQ dari render blueprint. Ubah ciri yang tertulis di sini.
