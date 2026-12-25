"use strict";
// Editor: penggambaran canvas foto dan panel ref (dipanggil lewat requestAnimationFrame).

const REDUCED_MOTION = window.matchMedia("(prefers-reduced-motion: reduce)");

Object.assign(Editor, {
  redraw() {
    if (this._raf) return;
    this._raf = requestAnimationFrame(() => { this._raf = 0; this.draw(); });
  },

  photoDims() {
    if (this.st && this.st.photo_size) return this.st.photo_size;
    if (this.imgReady) return [this.img.naturalWidth, this.img.naturalHeight];
    return [1728, 1728];
  },

  refDims() {
    if (this.refReady) return [this.refImg.naturalWidth, this.refImg.naturalHeight];
    const r = this.st && this.st.meta && this.st.meta.resolution;
    return r && r.width ? [r.width, r.height] : [1408, 1408];
  },

  draw() {
    if (!this.active) return;
    const v = this.pv;
    if (!v.ready()) v.resize();
    if (!v.ready()) return;
    if (this.needFit && this.st) {
      const [w, h] = this.photoDims();
      if (v.fit(w, h)) this.needFit = false;
    }
    this.drawPhoto();
    if (this.showRef) {
      const r = this.rv;
      if (!r.ready()) r.resize();
      if (r.ready()) {
        if (this.needRefFit && this.st) {
          const [w, h] = this.refDims();
          if (r.fit(w, h) && (this.refReady || this.refBlank)) this.needRefFit = false;
        }
        this.drawRef();
      }
    }
    const z = `Zoom ${Math.round(v.s * 100)}%`;
    if (z !== this._zoomText) { this._zoomText = z; $("zoom-label").textContent = z; }
    // Selama ada segmentasi ulang yang ditunggu, terus gambar ulang agar cincin berputar.
    if ((this.pendingClick || this.pendingPoint) && !REDUCED_MOTION.matches) this.redraw();
  },

  drawPhoto() {
    const v = this.pv, c = v.ctx, s = v.s;
    v.beginImage();
    const [W, H] = this.photoDims();
    if (this.imgReady) c.drawImage(this.img, 0, 0);
    else { c.fillStyle = "#3a3b3f"; c.fillRect(0, 0, W, H); }
    const st = this.st;
    if (!st) return;
    const anns = st.annotations;
    c.lineJoin = "round";
    for (const a of anns) {
      if (a.aid === this.sel) continue;
      const g = this.geom.get(a.aid);
      const col = Classes.color(a.class_name);
      if (g.path) {
        c.fillStyle = col.fill;
        c.fill(g.path);
        c.lineWidth = 1.5 / s;
        c.strokeStyle = col.stroke;
        c.stroke(g.path);
      }
      if (a.flags.length) this.flagOutline(c, g, a, s);
    }
    const sa = this.ann(this.sel);
    if (sa) {
      const g = this.geom.get(sa.aid);
      const col = Classes.color(sa.class_name);
      const path = this.mode === "editpoly" && this.editPath ? this.editPath : g.path;
      if (path) {
        c.fillStyle = col.fillSel;
        c.fill(path);
        c.lineWidth = 4.5 / s;
        c.strokeStyle = "rgba(0,0,0,0.9)";
        c.stroke(path);
        c.lineWidth = 2.2 / s;
        c.strokeStyle = col.stroke;
        c.stroke(path);
      }
      if (sa.flags.length) this.flagOutline(c, g, sa, s);
    }
    for (const a of anns) {
      const col = Classes.color(a.class_name);
      const [px, py] = this.pointOf(a);
      const isSel = a.aid === this.sel;
      c.beginPath();
      c.arc(px, py, (isSel ? 4.5 : 2.5) / s, 0, Math.PI * 2);
      c.fillStyle = isSel ? "#ffffff" : col.stroke;
      c.fill();
      c.lineWidth = (isSel ? 2 : 1) / s;
      c.strokeStyle = isSel ? "#000000" : col.outline;
      c.stroke();
    }

    v.beginScreen();
    if (this.labels) {
      c.font = "600 11px system-ui, sans-serif";
      c.textAlign = "center";
      c.textBaseline = "bottom";
      c.lineWidth = 3;
      for (const a of anns) {
        const g = this.geom.get(a.aid);
        const lx = v.toScreenX(g.lx), ly = v.toScreenY(g.ly) - 3;
        if (lx < -20 || ly < -5 || lx > v.w + 20 || ly > v.h + 20) continue;
        const col = Classes.color(a.class_name);
        const isSel = a.aid === this.sel;
        c.strokeStyle = isSel ? "rgba(0,0,0,0.85)" : col.outline;
        c.strokeText(a.code, lx, ly);
        c.fillStyle = isSel ? "#ffffff" : col.stroke;
        c.fillText(a.code, lx, ly);
      }
    }
    // Klik Shift/Alt yang sudah diproses tidak digambar lagi; hanya klik yang sedang diproses yang tampil.
    const pc = this.pendingClick;
    if (pc) {
      const sign = pc.kind === "neg" ? "−" : "+";
      const color = pc.kind === "neg" ? "#ff4040" : pc.kind === "add" ? "#ffffff" : "#2fd35a";
      const x = v.toScreenX(pc.x), y = v.toScreenY(pc.y);
      this.signMarker(c, x, y, sign, color);
      this.busySpinner(c, x, y);
    }
    const pp = this.pendingPoint;
    if (pp) this.busySpinner(c, v.toScreenX(pp.x), v.toScreenY(pp.y));
    if (this.mode === "editpoly" && this.editPoly) {
      const p = this.editPoly, n = p.length / 2;
      // Bulatan kecil di tengah tiap sisi: tanda bahwa sisi bisa diklik untuk menambah simpul.
      c.lineWidth = 1.5;
      for (let k = 0; k < n; k++) {
        const j = (k + 1) % n;
        const mx = v.toScreenX((p[2 * k] + p[2 * j]) / 2), my = v.toScreenY((p[2 * k + 1] + p[2 * j + 1]) / 2);
        c.beginPath();
        c.arc(mx, my, 3, 0, Math.PI * 2);
        c.fillStyle = "rgba(255,255,255,0.35)";
        c.fill();
        c.strokeStyle = "rgba(0,0,0,0.8)";
        c.stroke();
      }
      for (let i = 0; i < p.length; i += 2) {
        const x = v.toScreenX(p[i]), y = v.toScreenY(p[i + 1]);
        c.fillStyle = "#ffffff";
        c.fillRect(x - 4, y - 4, 8, 8);
        c.strokeStyle = "#000000";
        c.strokeRect(x - 4, y - 4, 8, 8);
      }
    }
    if (this.mode === "align") this.pairMarkers(c, v, "p");
  },

  flagOutline(c, g, a, s) {
    c.save();
    c.setLineDash([6 / s, 4 / s]);
    c.lineWidth = 2 / s;
    c.strokeStyle = FLAG_RED;
    if (g.path) c.stroke(g.path);
    else {
      c.beginPath();
      c.arc(a.point[0], a.point[1], 16, 0, Math.PI * 2);
      c.stroke();
    }
    c.restore();
  },

  // Cincin berputar + label "Memproses…" di titik yang sedang disegmentasi ulang.
  busySpinner(c, x, y) {
    const still = REDUCED_MOTION.matches;
    const a0 = still ? -Math.PI / 2 : (performance.now() / 1000) * 2 * Math.PI;
    c.save();
    c.lineCap = "round";
    c.beginPath();
    c.arc(x, y, 16, 0, Math.PI * 2);
    c.lineWidth = 6;
    c.strokeStyle = "rgba(0,0,0,0.55)";
    c.stroke();
    c.beginPath();
    c.arc(x, y, 16, a0, a0 + Math.PI * 1.3);
    c.lineWidth = 3;
    c.strokeStyle = "#ffffff";
    c.stroke();
    const text = "Memproses…";
    c.font = "600 12px system-ui, sans-serif";
    c.textAlign = "left";
    c.textBaseline = "middle";
    const w = c.measureText(text).width;
    c.fillStyle = "rgba(0,0,0,0.78)";
    c.fillRect(x + 22, y - 11, w + 14, 22);
    c.fillStyle = "#ffffff";
    c.fillText(text, x + 29, y + 0.5);
    c.restore();
  },

  signMarker(c, x, y, sign, color) {
    c.beginPath();
    c.arc(x, y, 7, 0, Math.PI * 2);
    c.fillStyle = color;
    c.fill();
    c.lineWidth = 1.5;
    c.strokeStyle = "#000000";
    c.stroke();
    c.fillStyle = "#000000";
    c.font = "700 12px system-ui, sans-serif";
    c.textAlign = "center";
    c.textBaseline = "middle";
    c.fillText(sign, x, y + 0.5);
  },

  pairMarkers(c, v, side) {
    c.font = "700 11px system-ui, sans-serif";
    c.textAlign = "center";
    c.textBaseline = "middle";
    this.pairs.forEach((q, i) => {
      const pt = q[side];
      if (!pt) return;
      const x = v.toScreenX(pt[0]), y = v.toScreenY(pt[1]);
      const open = !(q.r && q.p);
      c.beginPath();
      c.moveTo(x - 14, y); c.lineTo(x - 5, y);
      c.moveTo(x + 5, y); c.lineTo(x + 14, y);
      c.moveTo(x, y - 14); c.lineTo(x, y - 5);
      c.moveTo(x, y + 5); c.lineTo(x, y + 14);
      c.lineWidth = 3; c.strokeStyle = "#000000"; c.stroke();
      c.lineWidth = 1.5; c.strokeStyle = "#ffd400"; c.stroke();
      c.beginPath();
      c.arc(x + 14, y - 14, 9, 0, Math.PI * 2);
      c.fillStyle = open ? "#ffffff" : "#ffd400";
      c.fill();
      c.lineWidth = 1.5; c.strokeStyle = "#000000"; c.stroke();
      c.fillStyle = "#000000";
      c.fillText(String(i + 1), x + 14, y - 13.5);
    });
  },

  drawRef() {
    const v = this.rv, c = v.ctx;
    v.beginImage();
    const [W, H] = this.refDims();
    if (this.refReady) c.drawImage(this.refImg, 0, 0);
    else { c.fillStyle = this.refBlank ? "#ecebe6" : "#3a3b3f"; c.fillRect(0, 0, W, H); }
    v.beginScreen();
    const selPin = this.pinFor(this.sel);
    const showNum = v.s >= 0.9;
    c.font = "600 10px system-ui, sans-serif";
    c.textAlign = "left";
    c.textBaseline = "middle";
    for (const p of this.pins) {
      const x = v.toScreenX(p.x), y = v.toScreenY(p.y);
      if (x < -20 || y < -20 || x > v.w + 20 || y > v.h + 20) continue;
      const cc = Classes.color(p.class_name);
      c.beginPath();
      c.arc(x, y, 6, 0, Math.PI * 2);
      c.lineWidth = 3.5; c.strokeStyle = cc.outline; c.stroke();
      c.lineWidth = 2; c.strokeStyle = cc.stroke; c.stroke();
      if (showNum) {
        const t = `${p.index} ${p.code}`;
        c.lineWidth = 3; c.strokeStyle = cc.outline;
        c.strokeText(t, x + 8, y);
        c.fillStyle = cc.stroke;
        c.fillText(t, x + 8, y);
      }
    }
    if (selPin) {
      const x = v.toScreenX(selPin.x), y = v.toScreenY(selPin.y);
      c.beginPath();
      c.arc(x, y, 12, 0, Math.PI * 2);
      c.lineWidth = 4; c.strokeStyle = "#000000"; c.stroke();
      c.lineWidth = 2; c.strokeStyle = "#ffffff"; c.stroke();
    }
    if (this.mode === "align") this.pairMarkers(c, v, "r");
  },
});
