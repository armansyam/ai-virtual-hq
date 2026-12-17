// Memotret halaman web publik untuk riset visual karyawan (alat `view`): HP 390x844 (3 layar) + desktop 1366x900 (1 layar).
// Pemakaian: node snap-url.js <url> <outDir>   → {"ok":true,"files":[...]}
const fs = require("fs");
const path = require("path");
const { withBrowser, guardInternal, done } = require("./browser");
const [url, outDir] = process.argv.slice(2);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

done(withBrowser(async (browser) => {
  if (!/^https?:\/\//i.test(url || "") || !outDir) throw new Error("Pemakaian: node snap-url.js <url> <outDir>");
  fs.mkdirSync(outDir, { recursive: true });
  const files = [];
  const open = async (vp, ua) => {
    const page = await browser.newPage();
    await guardInternal(page);
    if (ua) await page.setUserAgent(ua);
    await page.setViewport(vp);
    await page.goto(url, { waitUntil: "networkidle2", timeout: 30000 }).catch(async () => {
      await page.goto(url, { waitUntil: "domcontentloaded", timeout: 20000 });
    });
    await sleep(1500);
    return page;
  };
  const m = await open({ width: 390, height: 844, deviceScaleFactor: 2, isMobile: true, hasTouch: true },
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1");
  for (let i = 1; i <= 3; i++) {
    const f = path.join(outDir, `m-${i}.jpg`);
    await m.screenshot({ path: f, type: "jpeg", quality: 80 });
    files.push(f);
    const more = await m.evaluate(() => { const y = window.scrollY; window.scrollBy(0, window.innerHeight); return window.scrollY > y; });
    if (!more) break;
    await sleep(900);
  }
  await m.close();
  const d = await open({ width: 1366, height: 900, deviceScaleFactor: 1 });
  const fd = path.join(outDir, "d-1.jpg");
  await d.screenshot({ path: fd, type: "jpeg", quality: 80 });
  files.push(fd);
  return { files };
}));
