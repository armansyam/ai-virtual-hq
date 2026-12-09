// Merasterkan ornamen SVG berlapis (gradasi, bayangan, tekstur filter) menjadi PNG transparan untuk tema.
// Pemakaian: node rasterize.js <in.svg> <out.png> [skala=2]
// Ukuran diambil dari atribut width/height SVG, atau dari viewBox bila tidak ada. Maksimal 2400px per sisi setelah skala.
const fs = require("fs");
const path = require("path");
const puppeteer = require(path.join(__dirname, "..", "reel-factory", "node_modules", "puppeteer-core"));
const { resolveChrome } = require("./chrome");

const [svgPath, outPath, scaleArg] = process.argv.slice(2);
if (!svgPath || !outPath) {
  console.error("Pemakaian: node rasterize.js <in.svg> <out.png> [skala]");
  process.exit(2);
}
const scale = Math.min(4, Math.max(1, Number(scaleArg) || 2));
const svg = fs.readFileSync(svgPath, "utf-8");
if (!/<svg[\s>]/i.test(svg)) {
  console.error("Berkas bukan SVG.");
  process.exit(3);
}

(async () => {
  const browser = await puppeteer.launch({ executablePath: resolveChrome(), headless: true, args: ["--no-sandbox"] });
  try {
    const page = await browser.newPage();
    // Tanpa jaringan: ornamen harus mandiri.
    await page.setRequestInterception(true);
    page.on("request", (req) => (req.url().startsWith("data:") || req.url() === "about:blank" ? req.continue() : req.abort()));
    await page.setViewport({ width: 2400, height: 2400, deviceScaleFactor: 1 });
    await page.setContent(`<!doctype html><html><body style="margin:0;background:transparent">${svg}</body></html>`);
    const box = await page.evaluate(() => {
      const el = document.querySelector("svg");
      if (!el) return null;
      const w = parseFloat(el.getAttribute("width")), h = parseFloat(el.getAttribute("height"));
      const vb = el.viewBox && el.viewBox.baseVal;
      const width = w || (vb && vb.width) || 512, height = h || (vb && vb.height) || 512;
      el.setAttribute("width", width);
      el.setAttribute("height", height);
      el.style.display = "block";
      return { width, height };
    });
    if (!box) throw new Error("Elemen <svg> tidak ditemukan.");
    const s = Math.min(scale, 2400 / box.width, 2400 / box.height);
    await page.setViewport({ width: Math.ceil(box.width), height: Math.ceil(box.height), deviceScaleFactor: s });
    await page.screenshot({ path: outPath, omitBackground: true, clip: { x: 0, y: 0, width: box.width, height: box.height } });
    console.log(JSON.stringify({ ok: true, width: Math.round(box.width * s), height: Math.round(box.height * s) }));
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(String(e && e.message ? e.message : e));
  process.exit(1);
});
