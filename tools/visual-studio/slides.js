// Merender slide feed/carousel 1080x1350 dari spesifikasi yang sudah divalidasi server. Pemakaian: node slides.js <spec.json> <outDir>
const fs = require("fs");
const path = require("path");
const { withBrowser, done } = require("./browser");
const [specPath, outDir] = process.argv.slice(2);

done(withBrowser(async (browser) => {
  const { slides } = JSON.parse(fs.readFileSync(specPath, "utf8"));
  const page = await browser.newPage();
  await page.setViewport({ width: 1080, height: 1350, deviceScaleFactor: 1 });
  await page.goto("file://" + path.join(__dirname, "slides.html"));
  const ready = async () => {
    await page.evaluate(() => Promise.all([document.fonts.ready, ...[...document.images].map((m) => m.decode().catch(() => {})),
      ...[...document.querySelectorAll("[style*=url]")].map((el) => { const u = /url\(['"]?(.*?)['"]?\)/.exec(el.style.backgroundImage); if (!u) return 0; const im = new Image(); im.src = u[1]; return im.decode().catch(() => {}); })]));
  };
  const fonts = await page.evaluate(async () => { await Promise.all(["500 20px Cormorant", "italic 500 20px Cormorant", "400 20px 'DM Sans'", "400 20px Mono"].map((f) => document.fonts.load(f))); return [...document.fonts].filter((f) => f.status === "loaded").length; });
  if (fonts < 4) throw new Error("Font Visual Studio gagal dimuat");
  await page.evaluate((s) => { window.__s = s; build(s); }, slides);
  await ready();
  await page.evaluate(() => { settle(window.__s); build(window.__s); });
  await ready();
  const issues = await page.evaluate(() => audit(window.__s));
  if (issues.length) throw new Error([...new Set(issues)].slice(0, 6).join("; "));
  fs.mkdirSync(outDir, { recursive: true });
  const els = await page.$$(".slide");
  const files = [];
  for (let i = 0; i < els.length; i++) {
    const f = `slide-${String(i + 1).padStart(2, "0")}.png`;
    await els[i].screenshot({ path: path.join(outDir, f) });
    files.push(f);
  }
  return { files };
}));
