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
- **Skala huruf**: angka/judul ekstrem besar (clamp 48–96px) berdampingan dengan label kecil.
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

## E. Ciri bawaan blueprint per seksi (dari render terakhir)

Bagian ini dibuat otomatis oleh HQ dari render blueprint. Ubah ciri yang tertulis di sini.
