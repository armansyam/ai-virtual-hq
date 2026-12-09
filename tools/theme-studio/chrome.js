// Lokasi browser untuk alat Theme Studio. Mac lokal memakai browser terpasang; homelab Linux memakai chromium sistem
// atau chrome-headless-shell hasil tools/setup.sh.
const fs = require("fs");
const path = require("path");

function resolveChrome() {
  const local = path.join(__dirname, "..", ".browsers");
  const shells = fs.existsSync(local)
    ? fs.readdirSync(local, { recursive: true }).map((f) => path.join(local, String(f))).filter((f) => /chrome-headless-shell$/.test(f))
    : [];
  const cands = [
    process.env.CHROME_PATH,
    "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
    "/usr/bin/google-chrome",
    ...shells,
  ].filter(Boolean);
  const found = cands.find((c) => fs.existsSync(c));
  if (!found) throw new Error("Browser untuk memotret tidak ditemukan; jalankan tools/setup.sh atau set CHROME_PATH.");
  return found;
}

module.exports = { resolveChrome };
