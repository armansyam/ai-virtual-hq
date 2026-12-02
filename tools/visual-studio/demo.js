// Membuka demo tema luxvite.id dengan waktu virtual (setiap frame maju tepat 1/fps) supaya rekaman tidak patah-patah.
const { VIRTUAL_TIME } = require("./virtual-time");
const BASE_URL = process.env.LUXVITE_DEMO_BASE || "https://luxvite.id/demo";
const GUEST = "Bpk. Ahmad Fauzan & Istri";

async function openDemo(browser, theme, view) {
  const page = await browser.newPage();
  await page.setViewport(view);
  if (view.isMobile) await page.setUserAgent("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1");
  await page.evaluateOnNewDocument(VIRTUAL_TIME);
  const resp = await page.goto(`${BASE_URL}/${theme}?to=${encodeURIComponent(GUEST)}`, { waitUntil: "networkidle2", timeout: 60000 });
  if (!resp || resp.status() !== 200) throw new Error(`Demo ${theme} menjawab HTTP ${resp ? resp.status() : "?"}`);
  await page.evaluate(() => document.fonts && document.fonts.ready);
  return page;
}
const step = (page, ms, fps = 60) => page.evaluate((n, d) => { for (let i = 0; i < n; i++) window.__vtStep(d); }, Math.round((ms / 1000) * fps), 1000 / fps);

// Tombol tiap tema berbeda (Buka Undangan, View Invitation, Enter Celebration, ...): pakai fungsi engine dulu, teks tombol cadangan.
async function openInvitation(page) {
  const how = await page.evaluate(() => {
    const els = [...document.querySelectorAll("button, a, [role=button], [onclick]")].filter((e) => e.offsetParent !== null || getComputedStyle(e).position === "fixed");
    const byCall = els.find((e) => /openInvitation/i.test(e.getAttribute("onclick") || ""));
    const byText = els.find((e) => /buka|open|view invitation|enter|masuk|lihat undangan|mulai/i.test((e.innerText || "").trim()) && !/qr|check/i.test(e.innerText || ""));
    const el = byCall || byText;
    if (el) { el.click(); return el.innerText.trim() || "klik"; }
    if (typeof window.openInvitation === "function") { window.openInvitation(); return "openInvitation()"; }
    return "";
  });
  if (!how) throw new Error("Tombol pembuka undangan tidak ditemukan di demo tema ini");
  return how;
}
const scrollRange = (page) => page.evaluate(() => { const s = window.__findScroller(); window.__sc = s; return s ? s.scrollHeight - s.clientHeight : 0; });
module.exports = { openDemo, openInvitation, scrollRange, step };
