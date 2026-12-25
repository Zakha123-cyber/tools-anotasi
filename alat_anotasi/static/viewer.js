"use strict";
// Transformasi tampilan canvas (zoom/pan), geometri, dan penanganan mouse dasar.

const Keys = { space: false };

const Geo = {
  // Ray casting pada polygon datar [x1,y1,x2,y2,...] dalam koordinat foto.
  pointInPoly(x, y, poly) {
    let inside = false;
    const n = poly.length;
    for (let i = 0, j = n - 2; i < n; j = i, i += 2) {
      const xi = poly[i], yi = poly[i + 1], xj = poly[j], yj = poly[j + 1];
      if ((yi > y) !== (yj > y) && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) inside = !inside;
    }
    return inside;
  },
  area(poly) {
    let s = 0;
    const n = poly.length;
    for (let i = 0, j = n - 2; i < n; j = i, i += 2) s += poly[j] * poly[i + 1] - poly[i] * poly[j + 1];
    return Math.abs(s) / 2;
  },
  bbox(poly) {
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    for (let i = 0; i < poly.length; i += 2) {
      const x = poly[i], y = poly[i + 1];
      if (x < x0) x0 = x;
      if (x > x1) x1 = x;
      if (y < y0) y0 = y;
      if (y > y1) y1 = y;
    }
    return [x0, y0, x1, y1];
  },
  path(poly) {
    const p = new Path2D();
    p.moveTo(poly[0], poly[1]);
    for (let i = 2; i < poly.length; i += 2) p.lineTo(poly[i], poly[i + 1]);
    p.closePath();
    return p;
  },
};

class View {
  constructor(canvas, bg) {
    this.cv = canvas;
    this.ctx = canvas.getContext("2d");
    this.bg = bg;
    this.s = 1; this.tx = 0; this.ty = 0;
    this.w = 0; this.h = 0; this.dpr = 1;
    this.fitScale = 0;
  }
  // Menyesuaikan ukuran piksel canvas dengan elemen induk; titik tengah tampilan dipertahankan.
  resize() {
    const r = this.cv.parentElement.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) return false;
    const dpr = window.devicePixelRatio || 1;
    if (this.w) {
      this.tx += (r.width - this.w) / 2;
      this.ty += (r.height - this.h) / 2;
    }
    this.w = r.width; this.h = r.height; this.dpr = dpr;
    this.cv.width = Math.round(r.width * dpr);
    this.cv.height = Math.round(r.height * dpr);
    this.cv.style.width = r.width + "px";
    this.cv.style.height = r.height + "px";
    return true;
  }
  ready() { return this.w > 0 && this.h > 0; }
  fit(iw, ih) {
    if (!this.ready() || !iw || !ih) return false;
    const s = Math.min(this.w / iw, this.h / ih) * 0.98;
    this.s = s; this.fitScale = s;
    this.tx = (this.w - iw * s) / 2;
    this.ty = (this.h - ih * s) / 2;
    return true;
  }
  toImage(sx, sy) { return [(sx - this.tx) / this.s, (sy - this.ty) / this.s]; }
  toScreenX(x) { return x * this.s + this.tx; }
  toScreenY(y) { return y * this.s + this.ty; }
  zoomAt(sx, sy, factor) {
    const min = this.fitScale ? this.fitScale * 0.5 : 0.02;
    const ns = Math.min(24, Math.max(min, this.s * factor));
    this.tx = sx - ((sx - this.tx) * ns) / this.s;
    this.ty = sy - ((sy - this.ty) * ns) / this.s;
    this.s = ns;
  }
  panBy(dx, dy) { this.tx += dx; this.ty += dy; }
  centerOn(x, y, minScale) {
    if (minScale && this.s < minScale) this.s = minScale;
    this.tx = this.w / 2 - x * this.s;
    this.ty = this.h / 2 - y * this.s;
  }
  // Mulai frame: bersihkan lalu pasang transformasi koordinat gambar.
  beginImage() {
    const c = this.ctx;
    c.setTransform(1, 0, 0, 1, 0, 0);
    c.fillStyle = this.bg;
    c.fillRect(0, 0, this.cv.width, this.cv.height);
    c.setTransform(this.dpr * this.s, 0, 0, this.dpr * this.s, this.dpr * this.tx, this.dpr * this.ty);
    c.imageSmoothingEnabled = this.s < 3;
  }
  beginScreen() { this.ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0); }
}

function localPos(cv, e) {
  const r = cv.getBoundingClientRect();
  return [e.clientX - r.left, e.clientY - r.top];
}

// Seret dengan listener di window supaya tetap jalan saat kursor keluar canvas.
function trackDrag(cv, onMove, onUp) {
  const mv = (e) => { const [x, y] = localPos(cv, e); onMove(x, y, e); };
  const up = (e) => {
    window.removeEventListener("mousemove", mv);
    window.removeEventListener("mouseup", up);
    const [x, y] = localPos(cv, e);
    onUp(x, y, e);
  };
  window.addEventListener("mousemove", mv);
  window.addEventListener("mouseup", up);
}

const PAN_THRESHOLD_PX = 4;

// Roda dari touchpad (dua jari) dibedakan dari roda mouse lewat bentuk deltanya:
// mouse memberi deltaY bulat dan besar (biasanya 100/120), touchpad memberi delta kecil, pecahan, atau ada deltaX.
// Chrome di Windows membagi delta roda mouse dengan skala layar (125% -> 80, 150% -> 66,67), jadi
// wheelDelta lama (kelipatan 120 per takik mouse) dipakai lebih dulu untuk mengenali mouse.
function isTouchpadScroll(e) {
  const wy = e.wheelDeltaY || 0;
  if (wy !== 0 && wy % 120 === 0 && !e.wheelDeltaX) return false;
  return e.deltaMode === 0 && (e.deltaX !== 0 || !Number.isInteger(e.deltaY) || Math.abs(e.deltaY) < 40);
}

// Roda/cubit = zoom di kursor; dua jari touchpad, tombol tengah, spasi+kiri, atau seret area kosong = geser.
// Klik kiri lain diteruskan ke h.down(e, sx, sy); gerakan biasa ke h.hover.
// h.canPan(e, sx, sy) (opsional): true bila tekan kiri di area kosong; seret > 4 px menggeser, tanpa seret jadi h.down.
function attachCanvas(view, h) {
  const cv = view.cv;
  cv.addEventListener("wheel", (e) => {
    e.preventDefault();
    const [sx, sy] = localPos(cv, e);
    const unit = e.deltaMode === 1 ? 40 : e.deltaMode === 2 ? 400 : 1;
    if (e.ctrlKey) {
      const dy = Math.max(-300, Math.min(300, e.deltaY * unit));
      view.zoomAt(sx, sy, Math.min(1.25, Math.max(0.8, Math.exp(-dy * 0.01))));
    } else if (e.shiftKey) {
      view.panBy(-(e.deltaX || e.deltaY) * unit, 0);
    } else if (isTouchpadScroll(e)) {
      view.panBy(-e.deltaX, -e.deltaY);
    } else {
      const dy = Math.max(-300, Math.min(300, e.deltaY * unit));
      view.zoomAt(sx, sy, Math.exp(-dy * 0.0015));
    }
    h.changed();
  }, { passive: false });
  cv.addEventListener("mousedown", (e) => {
    if (e.button === 1 || (e.button === 0 && Keys.space)) {
      e.preventDefault();
      let lx = e.clientX, ly = e.clientY;
      cv.classList.add("panning");
      trackDrag(cv, (x, y, ev) => {
        view.panBy(ev.clientX - lx, ev.clientY - ly);
        lx = ev.clientX; ly = ev.clientY;
        h.changed();
      }, () => cv.classList.remove("panning"));
      return;
    }
    if (e.button !== 0) return;
    const [sx, sy] = localPos(cv, e);
    if (h.canPan && h.canPan(e, sx, sy)) {
      const x0 = e.clientX, y0 = e.clientY;
      let lx = x0, ly = y0, panning = false;
      trackDrag(cv, (x, y, ev) => {
        if (!panning) {
          if (Math.hypot(ev.clientX - x0, ev.clientY - y0) <= PAN_THRESHOLD_PX) return;
          panning = true;
          cv.classList.add("panning");
        }
        view.panBy(ev.clientX - lx, ev.clientY - ly);
        lx = ev.clientX; ly = ev.clientY;
        h.changed();
      }, () => {
        cv.classList.remove("panning");
        if (!panning) h.down(e, sx, sy);
      });
      return;
    }
    h.down(e, sx, sy);
  });
  cv.addEventListener("auxclick", (e) => { if (e.button === 1) e.preventDefault(); });
  cv.addEventListener("mousemove", (e) => {
    if (h.hover) { const [sx, sy] = localPos(cv, e); h.hover(e, sx, sy); }
  });
}
