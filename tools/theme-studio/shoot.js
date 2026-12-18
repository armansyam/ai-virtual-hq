// Memotret pratinjau draf tema (preview.html dari render.ts) di HP 390px dan desktop 1440px untuk kritik visual.
// Halaman disajikan seolah dari luxvite.id (intersepsi request) agar font, foto demo, dan aset satu origin seperti aslinya.
// Pemakaian: node shoot.js <preview.html> <outDir>
const fs = require("fs");
const path = require("path");
const puppeteer = require(path.join(__dirname, "..", "reel-factory", "node_modules", "puppeteer-core"));

const [previewPath, outDir, prefixArg, mobileArg, desktopArg] = process.argv.slice(2);
const PREFIX = prefixArg ? `${prefixArg}-` : "";
const MOBILE_SHOTS = Math.max(1, Number(mobileArg) || 8);
const DESKTOP_SHOTS = desktopArg === undefined ? 3 : Math.max(0, Number(desktopArg));
const pageErrors = [];
if (!previewPath || !outDir) {
  console.error("Pemakaian: node shoot.js <preview.html> <outDir>");
  process.exit(2);
}
const { resolveChrome } = require("./chrome");
const CHROME = resolveChrome();
const PAGE_URL = "https://luxvite.id/__hq-theme-preview";
const html = fs.readFileSync(previewPath, "utf-8");
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function openPage(browser, viewport) {
  const page = await browser.newPage();
  await page.setViewport(viewport);
  page.on("pageerror", (err) => pageErrors.push(String(err && err.message ? err.message : err).slice(0, 200)));
  await page.setRequestInterception(true);
  page.on("request", (req) => {
    if (req.url() === PAGE_URL) req.respond({ status: 200, contentType: "text/html; charset=utf-8", body: html });
    else req.continue();
  });
  await page.goto(PAGE_URL, { waitUntil: "networkidle2", timeout: 60000 });
  await page.evaluate(() => document.fonts && document.fonts.ready);
  await sleep(1500);
  return page;
}

// Sidik gaya per seksi: bentuk visual elemen di dalam tiap section[id] (tata letak, perataan, kartu, tipografi), tanpa warna
// (warna milik palet) dan tanpa opacity/transform (berubah selama animasi masuk). Dipakai server untuk menolak seksi yang
// gayanya masih sama dengan blueprint bawaan.
async function sectionFingerprint(page) {
  return page.evaluate(() => {
    const bucket = (v, step) => Math.round(v / step) * step;
    const out = {};
    for (const sec of document.querySelectorAll("section[id]")) {
      const sw = sec.getBoundingClientRect().width || 1;
      const items = [];
      for (const el of [sec, ...sec.querySelectorAll("*")].slice(0, 120)) {
        const cs = getComputedStyle(el);
        if (cs.display === "none" || el.tagName === "SCRIPT" || el.tagName === "svg" || el.closest("svg") && el.tagName !== "svg") continue;
        const r = el.getBoundingClientRect();
        items.push([
          el.tagName, cs.display, cs.flexDirection, cs.textAlign, cs.position, cs.float,
          (cs.gridTemplateColumns || "none").split(" ").length,
          parseFloat(cs.borderTopWidth) > 0 ? cs.borderTopStyle : "-",
          bucket(parseFloat(cs.borderTopLeftRadius) || 0, 4),
          cs.boxShadow === "none" ? 0 : 1,
          cs.backgroundImage === "none" ? 0 : 1,
          bucket(parseFloat(cs.fontSize) || 0, 2), cs.fontStyle, cs.textTransform,
          bucket(parseFloat(cs.letterSpacing) || 0, 1), cs.writingMode, cs.clipPath === "none" ? 0 : 1,
          bucket(r.width / sw, 0.1).toFixed(1),
        ].join("|"));
      }
      out[sec.id] = items;
    }
    return out;
  });
}

async function clickOpen(page) {
  const opened = await page.evaluate(() => {
    const el = [...document.querySelectorAll("button, a, [role=button], [onclick]")]
      .find((e) => /buka undangan|open invitation|buka/i.test((e.innerText || e.textContent || "").trim()) && e.offsetParent !== null);
    if (el) { el.click(); return true; }
    return false;
  });
  await sleep(2200);
  return opened;
}

// Layar yang wajib didukung sampul. Tinggi HP = area yang benar-benar terlihat di browser (bilah status + bilah alamat
// sudah dipotong), bukan tinggi layar fisik: iPhone 12 Pro 390x844 hanya menyisakan ~390x660 di Safari/Brave.
const FIT_VIEWPORTS = [
  { width: 360, height: 640, mobile: true },
  { width: 375, height: 667, mobile: true },
  { width: 390, height: 660, mobile: true },
  { width: 430, height: 932, mobile: true },
  { width: 1366, height: 768, mobile: false },
];

// Sampul harus tepat satu layar: tidak bisa di-scroll, tidak lebih tinggi dari layar, teks dan tombol Buka tidak terpotong.
// Teks tampilan di sampul (>= 20px) harus ikut diskala layar (bukan angka mati) dan di HP maksimal 10% lebar layar.
async function coverFit(page) {
  return page.evaluate(() => {
    const W = innerWidth, H = innerHeight, mobile = W < 900;
    const shown = (el) => {
      const r = el.getBoundingClientRect();
      if (r.width < 1 || r.height < 1) return false;
      for (let e = el; e; e = e.parentElement) {
        const cs = getComputedStyle(e);
        if (cs.display === "none" || cs.visibility === "hidden" || Number(cs.opacity) === 0) return false;
      }
      return true;
    };
    const btn = [...document.querySelectorAll("button, a, [role=button], [onclick]")]
      .find((e) => /buka undangan|open invitation|buka/i.test((e.innerText || e.textContent || "").trim()) && shown(e));
    if (!btn) return { found: false };
    // Sampul = leluhur tombol Buka terbesar yang menutup layar (biasanya position: fixed).
    let cover = null;
    for (let e = btn.parentElement; e && e !== document.body; e = e.parentElement) {
      const r = e.getBoundingClientRect();
      if (r.width >= W * 0.9 || (!mobile && r.width >= 380)) cover = e;
      if (getComputedStyle(e).position === "fixed") { cover = e; break; }
    }
    cover = cover || btn.parentElement;
    const cr = cover.getBoundingClientRect();
    const issues = [];
    const scrolls = [cover, ...cover.querySelectorAll("*")].some((el) => {
      const cs = getComputedStyle(el);
      return /(auto|scroll)/.test(cs.overflowY) && el.scrollHeight - el.clientHeight > 4 && el.getBoundingClientRect().height > H * 0.5;
    });
    if (scrolls) issues.push("sampul bisa di-scroll");
    if (cr.height > H + 2) issues.push(`sampul setinggi ${Math.round(cr.height)}px melebihi layar ${H}px`);
    const br = btn.getBoundingClientRect();
    if (br.bottom > H + 1 || br.top < -1) issues.push("tombol Buka Undangan terpotong/di luar layar");
    const texts = [];
    for (const el of cover.querySelectorAll("*")) {
      const own = [...el.childNodes].filter((n) => n.nodeType === 3).map((n) => n.textContent.trim()).join(" ").trim();
      if (!own || !shown(el)) continue;
      const r = el.getBoundingClientRect();
      const fs = parseFloat(getComputedStyle(el).fontSize) || 0;
      texts.push({ text: own.slice(0, 30), fs, cls: (el.className && String(el.className).split(" ")[0]) || el.tagName.toLowerCase() });
      if (r.bottom > H + 2 || r.top < -2) issues.push(`teks "${own.slice(0, 24)}" terpotong di tepi layar`);
      if (r.right > W + 2 || r.left < -2) issues.push(`teks "${own.slice(0, 24)}" meluber ke samping`);
      if (mobile && fs >= 20 && own.length > 3 && fs > W * 0.1 + 0.5) {
        issues.push(`huruf "${own.slice(0, 24)}" ${Math.round(fs)}px = ${Math.round((fs / W) * 100)}% lebar layar (maks 10%)`);
      }
    }
    return { found: true, issues: [...new Set(issues)].slice(0, 6), texts };
  });
}

async function fitChecks(browser) {
  const out = [];
  for (const vp of FIT_VIEWPORTS) {
    const p = await openPage(browser, { width: vp.width, height: vp.height, deviceScaleFactor: 1, isMobile: vp.mobile, hasTouch: vp.mobile });
    const res = await coverFit(p);
    if (vp.width === 360) {
      const f = path.join(outDir, `${PREFIX}mobile-00-cover-360x640.png`);
      await p.screenshot({ path: f });
      res.shot = f;
    }
    out.push({ viewport: `${vp.width}x${vp.height}`, mobile: vp.mobile, ...res });
    await p.close().catch(() => {});
  }
  // Huruf tampilan yang sama persis di 360 dan 430 px berarti ukurannya angka mati, tidak ikut layar.
  // Hanya huruf tampilan besar (>= 36px, bukan simbol seperti "&"): judul kecil yang tetap masih aman di semua HP.
  const big = (r) => Object.fromEntries((r.texts || []).filter((t) => t.fs >= 36 && t.text.length > 3).map((t) => [t.text, t]));
  const a = big(out.find((r) => r.viewport === "360x640") || {}), b = big(out.find((r) => r.viewport === "430x932") || {});
  out.fixedText = Object.keys(a).filter((k) => b[k] && Math.abs(a[k].fs - b[k].fs) < 0.5).map((k) => `${a[k].cls} "${k.slice(0, 24)}" ${Math.round(a[k].fs)}px`);
  return out;
}

async function scrollShots(page, prefix, count) {
  const files = [];
  const total = await page.evaluate(() => {
    const cands = [document.scrollingElement, ...document.querySelectorAll("*")].filter((el) => {
      if (!el) return false;
      const cs = el === document.scrollingElement ? null : getComputedStyle(el);
      return (!cs || /(auto|scroll)/.test(cs.overflowY)) && el.scrollHeight - el.clientHeight > 300;
    });
    cands.sort((a, b) => (b.scrollHeight - b.clientHeight) - (a.scrollHeight - a.clientHeight));
    window.__hqScroller = cands[0] || document.scrollingElement;
    return window.__hqScroller.scrollHeight - window.__hqScroller.clientHeight;
  });
  for (let i = 0; i < count; i++) {
    const y = Math.round((total * i) / Math.max(1, count - 1));
    await page.evaluate((yy) => { window.__hqScroller.scrollTo({ top: yy, behavior: "instant" }); }, y);
    await sleep(1300);
    const f = path.join(outDir, `${prefix}-${String(i + 1).padStart(2, "0")}.png`);
    await page.screenshot({ path: f });
    files.push(f);
  }
  return { files, total };
}

(async () => {
  fs.mkdirSync(outDir, { recursive: true });
  const browser = await puppeteer.launch({ executablePath: CHROME, headless: true, args: ["--no-sandbox", "--hide-scrollbars", "--mute-audio"] });
  try {
    const result = { mobile: [], desktop: [], opened: {} };
    if (process.env.FIT_ONLY === "1") {  // audit katalog: hanya cek sampul di 5 ukuran layar
      const fit = await fitChecks(browser);
      process.stdout.write(JSON.stringify({ ok: true, fit: fit.map(({ texts, ...r }) => r), fixedText: fit.fixedText }) + "\n");
      return;
    }
    // 390x660 = iPhone 12-14 di browser (area terlihat), agar foto kritik sama dengan yang dilihat tamu.
    const m = await openPage(browser, { width: 390, height: 660, deviceScaleFactor: 1, isMobile: true, hasTouch: true });
    const mCover = path.join(outDir, `${PREFIX}mobile-00-cover.png`);
    await m.screenshot({ path: mCover });
    result.mobile.push(mCover);
    result.opened.mobile = await clickOpen(m);
    result.fingerprint = await sectionFingerprint(m);
    if (process.env.FP_ONLY === "1") {
      process.stdout.write(JSON.stringify({ ok: true, opened: result.opened, fingerprint: result.fingerprint }) + "\n");
      return;
    }
    const ms = await scrollShots(m, `${PREFIX}mobile`, MOBILE_SHOTS);
    result.mobile.push(...ms.files);
    result.scrollHeightMobile = ms.total;
    await m.close().catch(() => {});
    if (process.env.FIT_CHECK !== "0" && !PREFIX) {
      const fit = await fitChecks(browser);
      result.fit = fit.map(({ texts, ...r }) => r);
      result.fixedText = fit.fixedText;
      const s = fit.find((r) => r.shot);
      if (s) result.mobile.push(s.shot);
    }

    if (DESKTOP_SHOTS > 0) {
      const d = await openPage(browser, { width: 1440, height: 900, deviceScaleFactor: 1 });
      const dCover = path.join(outDir, `${PREFIX}desktop-00-cover.png`);
      await d.screenshot({ path: dCover });
      result.desktop.push(dCover);
      result.opened.desktop = await clickOpen(d);
      const ds = await scrollShots(d, `${PREFIX}desktop`, DESKTOP_SHOTS);
      result.desktop.push(...ds.files);
      await d.close().catch(() => {});
    }
    process.stdout.write(JSON.stringify({ ok: true, ...result, pageErrors: [...new Set(pageErrors)].slice(0, 10) }) + "\n");
  } finally {
    try { await browser.close(); } catch (_) {}
  }
})().catch((e) => {
  console.error(e && e.stack ? e.stack : String(e));
  process.exit(1);
});
