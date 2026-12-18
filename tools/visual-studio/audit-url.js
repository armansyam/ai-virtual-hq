// Audit halaman web publik (alat `audit`): kecepatan di HP kelas menengah + aksesibilitas dasar + yang rusak.
// Pemakaian: node audit-url.js <url>   → {"ok":true,"status":200,"perf":{...},"a11y":{...},...}
const { withBrowser, guardInternal, done } = require("./browser");
const url = process.argv[2];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
// Jaringan 4G lambat + CPU 4x lebih pelan, agar angkanya mendekati HP pelanggan, bukan server kantor.
const NET = { offline: false, latency: 150, downloadThroughput: 500000, uploadThroughput: 190000 };
const CPU_SLOWDOWN = 4;

done(withBrowser(async (browser) => {
  if (!/^https?:\/\//i.test(url || "")) throw new Error("Pemakaian: node audit-url.js <url>");
  const page = await browser.newPage();
  await page.setViewport({ width: 390, height: 844, deviceScaleFactor: 2, isMobile: true, hasTouch: true });
  await page.setUserAgent("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1");
  await guardInternal(page);

  const cdp = await page.createCDPSession();
  await cdp.send("Network.enable");
  await cdp.send("Network.setCacheDisabled", { cacheDisabled: true });
  await cdp.send("Network.emulateNetworkConditions", NET);
  await cdp.send("Emulation.setCPUThrottlingRate", { rate: CPU_SLOWDOWN });

  const reqs = new Map();
  cdp.on("Network.responseReceived", (e) => reqs.set(e.requestId, { url: e.response.url, type: e.type, status: e.response.status, bytes: 0 }));
  cdp.on("Network.loadingFinished", (e) => { const r = reqs.get(e.requestId); if (r) r.bytes = e.encodedDataLength; });
  const failed = [];
  page.on("requestfailed", (r) => failed.push({ url: r.url(), why: (r.failure() || {}).errorText || "gagal" }));
  page.on("response", (r) => { if (r.status() >= 400) failed.push({ url: r.url(), why: String(r.status()) }); });
  const consoleErrors = [];
  page.on("console", (m) => { if (m.type() === "error") consoleErrors.push(m.text()); });
  page.on("pageerror", (e) => consoleErrors.push(String((e && e.message) || e)));

  await page.evaluateOnNewDocument(() => {
    window.__lux = { lcp: 0, cls: 0 };
    new PerformanceObserver((l) => { for (const e of l.getEntries()) window.__lux.lcp = e.startTime; }).observe({ type: "largest-contentful-paint", buffered: true });
    new PerformanceObserver((l) => { for (const e of l.getEntries()) if (!e.hadRecentInput) window.__lux.cls += e.value; }).observe({ type: "layout-shift", buffered: true });
  });
  let complete = true;
  let resp = await page.goto(url, { waitUntil: "load", timeout: 45000 }).catch(async () => {
    complete = false;
    return null;
  });
  if (page.url().startsWith("chrome-error:")) throw new Error("Halaman tidak bisa dibuka (tidak ada jawaban atau alamat diblokir)");
  await sleep(2500);
  const perf = await page.evaluate(() => {
    const nav = performance.getEntriesByType("navigation")[0] || {};
    const fcp = performance.getEntriesByName("first-contentful-paint")[0];
    return { ttfb: nav.responseStart || 0, fcp: fcp ? fcp.startTime : 0, lcp: window.__lux.lcp, cls: window.__lux.cls, load: nav.loadEventEnd || 0 };
  });

  await cdp.send("Emulation.setCPUThrottlingRate", { rate: 1 });
  await cdp.send("Network.emulateNetworkConditions", { offline: false, latency: 0, downloadThroughput: -1, uploadThroughput: -1 });
  // Gulir sampai bawah supaya gambar yang dimuat belakangan ikut diperiksa.
  for (let i = 0; i < 25; i++) {
    const more = await page.evaluate(() => { const y = window.scrollY; window.scrollBy(0, window.innerHeight); return window.scrollY > y; });
    if (!more) break;
    await sleep(300);
  }
  await sleep(1500);

  const a11y = await page.evaluate(() => {
    const seen = (el) => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el); return r.width > 0 && r.height > 0 && s.visibility !== "hidden" && s.display !== "none"; };
    const label = (el) => {
      const by = (el.getAttribute("aria-labelledby") || "").split(/\s+/).map((id) => (document.getElementById(id) || {}).textContent || "").join(" ");
      const labels = el.labels ? [...el.labels].map((l) => l.textContent).join(" ") : "";
      const inner = [...el.querySelectorAll("img[alt], svg title, [aria-label]")].map((n) => n.getAttribute("alt") || n.getAttribute("aria-label") || n.textContent).join(" ");
      const value = el.matches("input[type=submit], input[type=button]") ? el.value : "";
      return [el.getAttribute("aria-label"), by, labels, el.getAttribute("title"), el.matches("input, select, textarea") ? "" : el.textContent, inner, value].join(" ").trim();
    };
    const short = (el) => el.outerHTML.replace(/\s+/g, " ").slice(0, 110);
    const imgs = [...document.images].filter(seen);
    const controls = [...document.querySelectorAll("a[href], button, input:not([type=hidden]), select, textarea, [role=button]")].filter(seen);
    const nameless = controls.filter((el) => !label(el));
    const small = controls.filter((el) => { const r = el.getBoundingClientRect(); return (r.width < 24 || r.height < 24) && getComputedStyle(el).display !== "inline"; });
    let tinyText = 0;
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    for (let n = walker.nextNode(); n; n = walker.nextNode()) {
      const p = n.parentElement;
      if (p && n.textContent.trim().length > 2 && seen(p) && parseFloat(getComputedStyle(p).fontSize) < 12) tinyText++;
    }
    const oversized = imgs.filter((i) => i.naturalWidth > 1.5 * i.getBoundingClientRect().width * window.devicePixelRatio && i.naturalWidth > 800)
      .map((i) => ({ url: i.currentSrc || i.src, natural: i.naturalWidth, shown: Math.round(i.getBoundingClientRect().width) }));
    const viewport = (document.querySelector("meta[name=viewport]") || {}).content || "";
    return {
      noAlt: imgs.filter((i) => !i.hasAttribute("alt")).map((i) => (i.currentSrc || i.src).slice(0, 110)),
      nameless: nameless.map(short),
      smallTargets: small.map(short),
      tinyText,
      oversized,
      lang: document.documentElement.lang || "",
      title: document.title || "",
      description: (document.querySelector("meta[name=description]") || {}).content || "",
      viewport,
      zoomBlocked: /user-scalable\s*=\s*(no|0)|maximum-scale\s*=\s*1(\.0)?\b/i.test(viewport),
      h1: document.querySelectorAll("h1").length,
      overflowX: document.documentElement.scrollWidth > window.innerWidth + 1,
    };
  });

  const all = [...reqs.values()];
  const byType = {};
  for (const r of all) byType[r.type] = (byType[r.type] || 0) + r.bytes;
  const doc = all.find((r) => r.type === "Document");
  return {
    url, finalUrl: page.url(), status: resp ? resp.status() : doc ? doc.status : 0, complete,
    perf, a11y,
    requests: all.length,
    totalBytes: all.reduce((n, r) => n + r.bytes, 0),
    byType,
    heaviest: all.sort((a, b) => b.bytes - a.bytes).slice(0, 5).map((r) => ({ url: r.url.slice(0, 140), bytes: r.bytes })),
    failed: failed.slice(0, 10).map((f) => ({ url: f.url.slice(0, 140), why: f.why })),
    failedCount: failed.length,
    consoleErrors: consoleErrors.slice(0, 5).map((t) => t.slice(0, 200)),
  };
}));
