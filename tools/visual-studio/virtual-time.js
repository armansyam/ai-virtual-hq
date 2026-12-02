// Jam, timer, requestAnimationFrame, dan animasi CSS dimajukan manual per frame (lihat __vtStep).
module.exports.VIRTUAL_TIME = `(() => {
  const START = Date.now();
  let vt = 0;
  const RealDate = Date;
  class VDate extends RealDate {
    constructor(...a) { if (a.length === 0) super(START + vt); else super(...a); }
    static now() { return START + vt; }
  }
  window.Date = VDate;
  performance.now = () => vt;
  let nextId = 1;
  const timers = new Map();
  window.setTimeout = (fn, ms = 0, ...args) => { const id = nextId++; timers.set(id, { fn, at: vt + Math.max(0, +ms || 0), args, every: 0 }); return id; };
  window.setInterval = (fn, ms = 0, ...args) => { const id = nextId++; const every = Math.max(1, +ms || 1); timers.set(id, { fn, at: vt + every, args, every }); return id; };
  window.clearTimeout = window.clearInterval = (id) => timers.delete(id);
  let rafs = [];
  window.requestAnimationFrame = (cb) => { const id = nextId++; rafs.push({ id, cb }); return id; };
  window.cancelAnimationFrame = (id) => { rafs = rafs.filter((r) => r.id !== id); };
  Element.prototype.requestFullscreen = () => Promise.resolve();
  HTMLMediaElement.prototype.play = function () { return Promise.resolve(); };
  window.__vtStep = (dt) => {
    const target = vt + dt;
    for (let guard = 0; guard < 5000; guard++) {
      let next = null;
      for (const [id, t] of timers) if (t.at <= target && (!next || t.at < next[1].at)) next = [id, t];
      if (!next) break;
      const [id, t] = next;
      vt = Math.max(vt, t.at);
      if (t.every) t.at += t.every; else timers.delete(id);
      try { typeof t.fn === "function" ? t.fn(...t.args) : (0, eval)(t.fn); } catch (e) { console.warn("timer error", e && e.message); }
    }
    vt = target;
    const cur = rafs; rafs = [];
    for (const r of cur) { try { r.cb(vt); } catch (e) { console.warn("raf error", e && e.message); } }
    for (const a of document.getAnimations()) {
      try {
        if (a.playState === "finished") continue;
        const base = a.__vt === undefined ? (a.currentTime || 0) : a.__vt;
        a.pause();
        a.currentTime = base + dt;
        a.__vt = a.currentTime;
      } catch (e) { console.warn("animation error", e && e.message); }
    }
  };
  window.__findScroller = () => {
    const cands = [document.scrollingElement, ...document.querySelectorAll("*")].filter((el) => {
      if (!el) return false;
      const cs = el === document.scrollingElement ? null : getComputedStyle(el);
      const scrollable = !cs || /(auto|scroll)/.test(cs.overflowY);
      return scrollable && el.scrollHeight - el.clientHeight > 300;
    });
    cands.sort((a, b) => (b.scrollHeight - b.clientHeight) - (a.scrollHeight - a.clientHeight));
    return cands[0] || null;
  };
  window.__clickOpen = () => {
    const el = [...document.querySelectorAll("button, a, [role=button], [onclick]")]
      .find((e) => /buka undangan|open invitation|buka/i.test((e.innerText || e.textContent || "").trim()) && e.offsetParent !== null);
    if (el) { el.click(); return true; }
    return false;
  };
})();`;
