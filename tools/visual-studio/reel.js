// Reels 1080x1920 gaya Luxvite. Pemakaian: node reel.js <spec.json> <out.mp4>
// kind "tema": foto tema + judul + laptop + HP yang membuka dan men-scroll undangan asli, ditutup kartu "Coba sendiri" (acuan 18 Nov 2026).
// kind "alur": adegan langkah demi langkah dengan layar asli, judul serif, dan teks berjalan (acuan 27 Nov 2026).
const fs = require("fs");
const path = require("path");
const { spawn, execFileSync } = require("child_process");
const { withBrowser, ffmpeg, done } = require("./browser");
const { openDemo, openInvitation, scrollRange, step } = require("./demo");
const [specPath, outMp4] = process.argv.slice(2);
const spec = JSON.parse(fs.readFileSync(specPath, "utf8"));
const work = path.join(path.dirname(outMp4), "_frames");
fs.mkdirSync(work, { recursive: true });
const PHONE = { width: 390, height: 844, deviceScaleFactor: 1.5, isMobile: true, hasTouch: true };
const ease = (x) => (x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2);
const file = (p) => "file://" + encodeURI(p);
const local = (name) => "file://" + path.join(__dirname, name);
const ff = (args) => execFileSync(ffmpeg, ["-y", "-hide_banner", "-loglevel", "error", ...args], { maxBuffer: 1 << 26 });
const fontsReady = (page) => page.evaluate(() => Promise.all([document.fonts.ready, ...[...document.images].map((m) => m.decode().catch(() => {}))]));

function pipeVideo(out, fps) {
  const p = spawn(ffmpeg, ["-y", "-hide_banner", "-loglevel", "error", "-f", "image2pipe", "-framerate", String(fps), "-c:v", "mjpeg", "-i", "-",
    "-c:v", "libx264", "-preset", "fast", "-crf", "14", "-pix_fmt", "yuv420p", out], { stdio: ["pipe", "ignore", "inherit"] });
  const end = new Promise((res, rej) => p.on("close", (c) => (c === 0 ? res() : rej(new Error(`ffmpeg keluar ${c}`)))));
  return { write: (buf) => new Promise((r) => (p.stdin.write(buf) ? r() : p.stdin.once("drain", r))), close: () => { p.stdin.end(); return end; } };
}
async function still(browser, html, fn, arg, out, transparent) {
  const page = await browser.newPage();
  await page.setViewport({ width: 1080, height: 1920 });
  await page.goto(local(html));
  await page.evaluate(() => Promise.all(["500 20px Cormorant", "italic 500 20px Cormorant", "400 20px 'DM Sans'", "400 20px Mono"].map((f) => document.fonts.load(f))));
  const bad = await page.evaluate((f, a) => window[f](a), fn, arg);
  await fontsReady(page);
  await new Promise((r) => setTimeout(r, 400));
  await page.screenshot({ path: out, omitBackground: !!transparent });
  await page.close();
  if (Array.isArray(bad) && bad.length) throw new Error(bad.join("; "));
}

async function recordPhone(browser, theme, out) {
  const FPS = 60, page = await openDemo(browser, theme, PHONE);
  const cdp = await page.createCDPSession();
  const enc = pipeVideo(out, FPS);
  let n = 0;
  const shot = async () => { await page.evaluate((d) => window.__vtStep(d), 1000 / FPS); const s = await cdp.send("Page.captureScreenshot", { format: "jpeg", quality: 92 }); await enc.write(Buffer.from(s.data, "base64")); n++; };
  await step(page, 2600);                                 // lewati layar pembuka tema
  for (let i = 0; i < FPS * 1.6; i++) await shot();       // sampul dengan nama tamu
  await openInvitation(page);
  for (let i = 0; i < FPS * 1.7; i++) await shot();       // animasi pembukaan
  let range = await scrollRange(page);
  for (let k = 0; range < 800 && k < 4; k++) { await step(page, 700); await new Promise((r) => setTimeout(r, 500)); range = await scrollRange(page); }
  if (range < 800) throw new Error(`Undangan ${theme} tidak terbuka saat direkam (hanya bisa di-scroll ${range}px)`);
  // Berhenti di awal tiap seksi dengan jarak di bawah Dynamic Island, supaya judul seksi tidak pernah tertutup.
  const tops = await page.evaluate(() => {
    const sc = window.__sc, base = sc === document.scrollingElement ? 0 : sc.getBoundingClientRect().top;
    return [...new Set([...sc.querySelectorAll("section, [data-section], [id]")].filter((e) => e.offsetHeight > 320 && e.offsetWidth > 250)
      .map((e) => Math.round(e.getBoundingClientRect().top - base + sc.scrollTop - 58)))].sort((a, b) => a - b);
  });
  const path2 = [];
  let y = 0;
  for (const t of [...tops.filter((t) => t > 200 && t < range), range]) {
    while (t - y > 1150) { y += 700; path2.push(y); }     // seksi panjang: singgah di tengah
    if (t - y >= 420) { y = t; path2.push(y); }
  }
  // Maksimal 13 perhentian: sisanya dilewati merata, perhentian pertama dan terakhir tetap ada.
  const keep = path2.length <= 13 ? path2 : path2.filter((_, k) => k === 0 || k === path2.length - 1 || Math.floor((k * 13) / path2.length) !== Math.floor(((k - 1) * 13) / path2.length));
  y = 0;
  for (const to of keep) {
    const move = Math.round(FPS * Math.min(1.7, 0.85 + (to - y) / 2200)), hold = Math.round(FPS * 0.62);
    for (let i = 1; i <= move; i++) { await page.evaluate((v) => { window.__sc.scrollTop = v; }, y + (to - y) * ease(i / move)); await shot(); }
    y = to;
    for (let i = 0; i < hold; i++) await shot();
  }
  const reached = await page.evaluate(() => window.__sc.scrollTop);
  if (reached < range * 0.7) throw new Error(`Scroll undangan ${theme} berhenti di ${Math.round((reached / range) * 100)}%`);
  await enc.close();
  await page.close();
  return n / FPS;
}
async function desktopShot(browser, theme, out) {
  const page = await openDemo(browser, theme, { width: 1440, height: 900, deviceScaleFactor: 1.25 });
  await step(page, 2600);
  await openInvitation(page).catch(() => {});
  await step(page, 3000);
  await new Promise((r) => setTimeout(r, 800));
  await page.screenshot({ path: out, type: "jpeg", quality: 92 });
  await page.close();
}
// Beberapa layar asli satu tema (sampul, pembuka, lalu tiap bagian) untuk adegan alur.
async function phoneShots(browser, theme, n, prefix) {
  const page = await openDemo(browser, theme, { ...PHONE, deviceScaleFactor: 2 });
  const files = [], snap = async () => { const f = path.join(work, `${prefix}-${files.length}.jpg`); await page.screenshot({ path: f, type: "jpeg", quality: 92 }); files.push(f); };
  await step(page, 2600); await snap();
  if (n > 1) {
    await openInvitation(page); await step(page, 2600); await new Promise((r) => setTimeout(r, 500));
    const range = await scrollRange(page);
    for (let k = 1; k < n; k++) {
      await page.evaluate((v) => { if (window.__sc) window.__sc.scrollTop = v; }, range * (k / n) * 0.8);
      await step(page, 1400); await new Promise((r) => setTimeout(r, 500)); await step(page, 600); await snap();
    }
  }
  await page.close();
  return files;
}

function encode(inputs, filter, seconds, music, voices) {
  const args = [...inputs];
  const base = inputs.filter((x) => x === "-i").length;
  args.push("-stream_loop", "-1", "-i", music);
  let a = `[${base}:a]atrim=0:${seconds.toFixed(2)},asetpts=N/SR/TB,volume=${voices.length ? 0.13 : 1},afade=t=in:st=0:d=0.8,afade=t=out:st=${(seconds - 1.8).toFixed(2)}:d=1.8[m]`;
  voices.forEach((v, i) => { args.push("-i", v.file); a += `;[${base + 1 + i}:a]adelay=${Math.round(v.at * 1000)}|${Math.round(v.at * 1000)}[v${i}]`; });
  a += voices.length ? `;[m]${voices.map((_, i) => `[v${i}]`).join("")}amix=inputs=${voices.length + 1}:duration=first:normalize=0[au]` : ";[m]anull[au]";
  const run = (crf) => ff([...args, "-filter_complex", `${filter};${a}`, "-map", "[v]", "-map", "[au]", "-c:v", "libx264", "-preset", "medium", "-crf", String(crf),
    "-pix_fmt", "yuv420p", "-r", "60", "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-t", seconds.toFixed(2), "-movflags", "+faststart", outMp4]);
  run(20);
  for (const crf of [23, 26]) if (fs.statSync(outMp4).size > 14 * 1024 * 1024) run(crf);
}

async function tema(browser) {
  const base = path.join(work, "base.png"), frame = path.join(work, "frame.png"), end = path.join(work, "end.png"), desk = path.join(work, "desk.jpg"), phone = path.join(work, "phone.mp4");
  await desktopShot(browser, spec.theme, desk);
  await still(browser, "reel.html", "base", { ...spec, bg: file(spec.photo), desktop: file(desk) }, base);
  await still(browser, "reel.html", "frame", null, frame, true);
  await still(browser, "reel.html", "end", { title: `Demo ${spec.title}`, support: spec.support }, end);
  const t = await recordPhone(browser, spec.theme, phone), END = 3.4, X = 0.5, total = t + END - X;
  encode(["-loop", "1", "-framerate", "60", "-t", t.toFixed(3), "-i", base, "-i", phone, "-loop", "1", "-framerate", "60", "-t", t.toFixed(3), "-i", frame, "-loop", "1", "-framerate", "60", "-t", String(END), "-i", end],
    `[1:v]scale=380:822:flags=lanczos,setsar=1[ph];[0:v][ph]overlay=626:812[a];[a][2:v]overlay=0:0,format=yuv420p,setsar=1,fps=60,settb=AVTB[m];[3:v]format=yuv420p,setsar=1,fps=60,settb=AVTB[e];[m][e]xfade=transition=fade:duration=${X}:offset=${(t - X).toFixed(3)}[v]`,
    total, spec.music, []);
  ff(["-ss", "1", "-i", outMp4, "-frames:v", "1", "-update", "1", "-q:v", "2", outMp4.replace(/\.mp4$/, "-cover.jpg")]);
  return { seconds: total };
}

async function alur(browser) {
  const voices = [], scenes = [];
  let at = 0;
  for (let i = 0; i < spec.scenes.length; i++) {
    const s = spec.scenes[i], v = s.visual;
    let imgs;
    if (v.type === "laptop" && v.theme) { const f = path.join(work, `d${i}.jpg`); await desktopShot(browser, v.theme, f); imgs = [f]; }
    else if (v.type === "fan") { imgs = []; for (const th of v.themes) imgs.push(...(await phoneShots(browser, th, 1, `f${i}-${th}`))); }
    else if (v.theme) imgs = await phoneShots(browser, v.theme, 4, `p${i}`);
    else imgs = v.images;
    if (s.voiceFile) voices.push({ file: s.voiceFile, at: at + 0.1 });
    const seconds = s.speech ? s.speech + 0.45 : Math.max(3.6, Math.min(8, s.caption.split(/\s+/).length * 0.36 + 1.2));
    scenes.push({ ...s, seconds, visual: { type: v.type, imgs: imgs.map(file) } });
    at += seconds;
  }
  const page = await browser.newPage();
  await page.setViewport({ width: 1080, height: 1920 });
  await page.goto(local("alur.html"));
  await page.evaluate(() => Promise.all(["500 20px Cormorant", "italic 500 20px Cormorant", "600 20px 'DM Sans'"].map((f) => document.fonts.load(f))));
  const { T, bad } = await page.evaluate((s) => setup(s), scenes);
  if (bad.length) throw new Error(bad.join("; "));
  await fontsReady(page);
  const FPS = 30, total = T + 0.6, vid = path.join(work, "alur.mp4"), enc = pipeVideo(vid, FPS), cdp = await page.createCDPSession();
  for (let i = 0; i < Math.round(total * FPS); i++) {
    await page.evaluate((t) => at(t), i / FPS);
    const s = await cdp.send("Page.captureScreenshot", { format: "jpeg", quality: 93 });
    await enc.write(Buffer.from(s.data, "base64"));
  }
  await enc.close();
  encode(["-i", vid], "[0:v]fps=60,format=yuv420p[v]", total, spec.music, voices);
  ff(["-ss", "2", "-i", outMp4, "-frames:v", "1", "-update", "1", "-q:v", "2", outMp4.replace(/\.mp4$/, "-cover.jpg")]);
  return { seconds: total };
}

done(withBrowser(async (browser) => {
  const r = await (spec.kind === "alur" ? alur(browser) : tema(browser));
  // Lembar kontak: dipakai kritik visual dan pratinjau CEO.
  ff(["-i", outMp4, "-vf", `fps=${(9 / r.seconds).toFixed(4)},scale=360:-1,tile=9x1`, "-frames:v", "1", "-update", "1", "-q:v", "3", outMp4.replace(/\.mp4$/, "-sheet.jpg")]);
  fs.rmSync(work, { recursive: true, force: true });
  return { ...r, bytes: fs.statSync(outMp4).size };
}));
