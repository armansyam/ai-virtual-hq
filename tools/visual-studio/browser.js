// Peramban & ffmpeg dipinjam dari tools/reel-factory supaya hanya ada satu pemasangan npm.
const fs = require("fs");
const path = require("path");
const RF = path.join(__dirname, "..", "reel-factory");
const puppeteer = require(path.join(RF, "node_modules", "puppeteer-core"));
const ffmpeg = require(path.join(RF, "node_modules", "ffmpeg-static"));

// Logo merek tidak ikut repo publik: diambil dari brand/ milik perusahaan setiap kali aset belum ada.
function ensureLogo() {
  const dest = path.join(__dirname, "assets", "logo.png");
  if (fs.existsSync(dest)) return;
  const src = ["logo-hires.png", "logo.png"].map((f) => path.join(__dirname, "..", "..", "brand", f)).find((f) => fs.existsSync(f));
  if (!src) throw new Error("Logo tidak ditemukan: letakkan logo PNG transparan di brand/logo.png");
  fs.copyFileSync(src, dest);
}

function resolveChrome() {
  const local = path.join(__dirname, "..", ".browsers");
  const shells = fs.existsSync(local)
    ? fs.readdirSync(local, { recursive: true }).map((f) => path.join(local, String(f))).filter((f) => /chrome-headless-shell$/.test(f))
    : [];
  const found = [process.env.CHROME_PATH, "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser", "/usr/bin/chromium", "/usr/bin/chromium-browser",
    "/usr/bin/google-chrome", ...shells].filter(Boolean).find((c) => fs.existsSync(c));
  if (!found) throw new Error("Browser untuk merender tidak ditemukan; jalankan tools/setup.sh atau set CHROME_PATH.");
  return found;
}
async function withBrowser(fn) {
  ensureLogo();
  const browser = await puppeteer.launch({ executablePath: resolveChrome(), headless: "new",
    args: ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage", "--no-first-run", "--mute-audio", "--hide-scrollbars", "--allow-file-access-from-files", "--force-color-profile=srgb"] });
  try { return await fn(browser); } finally {
    await Promise.race([browser.close(), new Promise((r) => setTimeout(r, 5000))]);
    browser.process()?.kill("SIGKILL");
  }
}
function done(p) {
  p.then((r) => { console.log(JSON.stringify({ ok: true, ...r })); process.exit(0); })
    .catch((e) => { console.log(JSON.stringify({ ok: false, error: String((e && e.message) || e) })); process.exit(1); });
}
module.exports = { withBrowser, ffmpeg, done };
