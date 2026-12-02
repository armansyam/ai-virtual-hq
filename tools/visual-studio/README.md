# Visual Studio Luxvite

Merender feed/carousel (1080×1350) dan Reels (1080×1920) dengan gaya acuan Luxvite: Cormorant Garamond + aksen miring, DM Sans, label mono,
bidang warna rata (krem, gading, tinta, hitam, marun), dan komponen nyata (HP tema, foto, kartu tamu, RSVP, QR, polaroid, paket).

- `node slides.js <spec.json> <outDir>`: slide PNG; keluar dengan galat bila teks meluber, gambar gagal, atau kontras kurang.
- `node reel.js <spec.json> <outMp4>`: Reels `tema` (rekaman demo asli) atau `alur` (adegan langkah demi langkah).
- `brand.css`: token warna & huruf, dipakai bersama.

Logo: `assets/logo.png` tidak ikut repo; disalin otomatis dari `brand/logo-hires.png` atau `brand/logo.png`.
Font: Cormorant Garamond, DM Sans, Geist Mono (SIL Open Font License 1.1). `assets/qr-demo.svg` = QR asli ke luxvite.id/demo.
Memakai `puppeteer-core` dan `ffmpeg-static` dari `tools/reel-factory/node_modules`.
