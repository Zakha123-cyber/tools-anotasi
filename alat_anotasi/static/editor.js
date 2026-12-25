"use strict";
// Halaman editor per foto: canvas foto + panel ref, interaksi anotasi, panel samping.

const HIT_PX = 8;      // radius klik titik anotasi, piksel layar
const VERTEX_PX = 7;   // radius klik simpul polygon, piksel layar
const EDGE_PX = 6;     // jarak klik ke sisi polygon untuk menambah simpul, piksel layar
const MIN_VERTICES = 3;
const PIN_PX = 10;     // radius klik pin pada foto ref
const FLAG_RED = "#ff2626";
const STAGE_BG = "#2a2b2e";

const $ = (id) => document.getElementById(id);

const Editor = {
  active: false,
  id: null,
  st: null,
  geom: new Map(),
  sel: null,
  mode: "normal", // normal | add | editpoly | align
  img: null, imgReady: false,
  refImg: null, refReady: false, refFor: null, pins: [],
  refBlank: false, // tanpa foto ref: kanvas kosong seukuran `resolution` JSON berisi titik JSON
  showRef: false,
  needFit: false, needRefFit: false,
  editPoly: null, editPath: null, polyDirty: false,
  drag: null, pendingPoint: null, pendingClick: null,
  pairs: [],
  files: null,
  onlyFlagged: false,
  labels: true,
  loadSeq: 0,
  _raf: 0, _cursor: "", _zoomText: "",

  init() {
    this.pv = new View($("cv-photo"), STAGE_BG);
    this.rv = new View($("cv-ref"), STAGE_BG);
    attachCanvas(this.pv, {
      changed: () => this.redraw(),
      down: (e, sx, sy) => this.photoDown(e, sx, sy),
      canPan: (e, sx, sy) => this.photoEmpty(e, sx, sy),
      hover: (e, sx, sy) => this.photoHover(sx, sy),
    });
    this.pv.cv.addEventListener("contextmenu", (e) => this.photoContext(e));
    attachCanvas(this.rv, {
      changed: () => this.redraw(),
      down: (e, sx, sy) => this.refDown(e, sx, sy),
      canPan: (e, sx, sy) => this.refEmpty(sx, sy),
      hover: (e, sx, sy) => this.refHover(sx, sy),
    });
    const ro = new ResizeObserver(() => {
      this.pv.resize();
      if (this.showRef) this.rv.resize();
      this.redraw();
    });
    ro.observe($("photo-pane"));
    ro.observe($("ref-pane"));

    $("btn-prev").addEventListener("click", () => this.go(-1));
    $("btn-next").addEventListener("click", () => this.go(1));
    $("btn-fit").addEventListener("click", () => this.fit());
    $("btn-add").addEventListener("click", () => this.startAdd());
    $("btn-editpoly").addEventListener("click", () => this.startEditPoly());
    $("btn-editpoly2").addEventListener("click", () => this.startEditPoly());
    $("btn-ref").addEventListener("click", () => this.toggleRef());
    $("btn-align").addEventListener("click", () => this.startAlign());
    $("btn-delete").addEventListener("click", () => this.deleteSelected());
    $("btn-reset-refine").addEventListener("click", () => this.resetRefine());
    $("btn-done").addEventListener("click", () => this.markDoneAndNext());
    $("btn-undone").addEventListener("click", () => this.reopen());
    $("btn-pair").addEventListener("click", () => this.savePair());
    $("chk-labels").addEventListener("change", (e) => { this.labels = e.target.checked; e.target.blur(); this.redraw(); });
    $("chk-flagged").addEventListener("change", (e) => { this.onlyFlagged = e.target.checked; e.target.blur(); this.renderAnnList(); });
    $("sel-class").addEventListener("change", (e) => { e.target.blur(); this.changeClass(e.target.value); });
    $("sel-new-class").addEventListener("change", (e) => { e.target.blur(); this.renderModebar(); });
    $("mode-actions").addEventListener("click", (e) => {
      const b = e.target.closest("button[data-act]");
      if (b) this.modeAction(b.dataset.act);
    });
    $("st-notice").addEventListener("click", (e) => {
      const b = e.target.closest("button[data-act]");
      if (b && b.dataset.act === "process") Process.start([this.id]);
      if (b && b.dataset.act === "align") this.startAlign();
      if (b && b.dataset.act === "ref") this.setShowRef(true);
    });
    Process.onChange((p, finished) => {
      if (!this.active) return;
      if (finished) this.open(this.id);
      else this.renderNotice();
    });
    this.renderHelp();
  },

  // ---------- muat & navigasi ----------

  async open(id) {
    this.active = true;
    if (this.id !== id) {
      this.setMode("normal");
      this.id = id;
      this.st = null;
      this.sel = null;
      this.geom.clear();
      this.img = null; this.imgReady = false;
      this.refFor = null; this.refReady = false; this.refBlank = false; this.pins = [];
      this.needFit = true; this.needRefFit = true;
      this.files = null;
      $("photo-loading").hidden = false;
      $("photo-loading").textContent = "Memuat…";
      this.renderSide();
      this.redraw();
    }
    const seq = ++this.loadSeq;
    if (!List.loaded) await List.fetch();
    const st = await Api.get(`/api/items/${id}`);
    if (seq !== this.loadSeq || this.id !== id) return;
    if (!st) { location.hash = "#/"; return; }
    this.applyState(st);
    if (Process.state === null) Process.poll();
  },

  close() {
    this.active = false;
    this.setMode("normal");
    this.loadSeq++;
  },

  applyState(st) {
    const prev = this.st && this.st.item_id === st.item_id ? this.st : null;
    this.st = st;
    Classes.set(st.classes || []);
    this.geom.clear();
    for (const a of st.annotations) {
      if (a.polygon && a.polygon.length >= 6) {
        const bb = Geo.bbox(a.polygon);
        this.geom.set(a.aid, {
          path: Geo.path(a.polygon), bbox: bb, area: Geo.area(a.polygon),
          lx: (bb[0] + bb[2]) / 2, ly: bb[1],
        });
      } else {
        this.geom.set(a.aid, { path: null, bbox: null, area: 0, lx: a.point[0], ly: a.point[1] - 6 });
      }
    }
    if (this.sel && !this.geom.has(this.sel)) this.sel = null;
    if (this.mode === "editpoly" && !this.sel) this.setMode("normal");
    if (!this.editable() && (this.mode === "add" || this.mode === "editpoly")) this.setMode("normal");
    List.updateItem(st);
    if (!prev || prev.photo !== st.photo) this.loadPhoto();
    if (!prev || prev.ref !== st.ref || prev.json !== st.json) {
      this.refFor = null;
      if (this.showRef) this.ensureRef();
    }
    this.renderSide();
    this.updateNav();
    this.redraw();
  },

  loadPhoto() {
    const st = this.st;
    const msg = $("photo-loading");
    this.imgReady = false;
    const img = new Image();
    this.img = img;
    if (!st.photo) { msg.hidden = false; msg.textContent = "File foto tidak ada"; return; }
    msg.hidden = false;
    msg.textContent = "Memuat foto…";
    img.decoding = "async";
    img.onload = () => {
      if (this.img !== img) return;
      this.imgReady = true;
      msg.hidden = true;
      if (!this.st.photo_size) this.needFit = true;
      this.redraw();
    };
    img.onerror = () => {
      if (this.img !== img) return;
      msg.textContent = "Foto gagal dimuat";
    };
    img.src = `/api/items/${st.item_id}/photo?f=${encodeURIComponent(baseName(st.photo))}`;
  },

  ensureRef() {
    const st = this.st;
    if (!st || this.refFor === st.item_id) return;
    const id = st.item_id;
    this.refFor = id;
    this.refReady = false;
    this.refBlank = !st.ref;
    this.pins = [];
    this.needRefFit = true;
    const msg = $("ref-loading");
    $("ref-label").textContent = st.ref ? "Foto ref (titik JSON asli)"
      : "Foto ref tidak ada: titik JSON di kanvas kosong";
    if (st.json) {
      Api.get(`/api/items/${id}/pins`, { quiet: true, silent: true }).then((r) => {
        if (this.refFor === id) { this.pins = r || []; this.redraw(); }
      });
    }
    if (!st.ref) { msg.hidden = true; this.refImg = null; this.redraw(); return; }
    msg.hidden = false;
    msg.textContent = "Memuat foto ref…";
    const img = new Image();
    this.refImg = img;
    img.onload = () => {
      if (this.refImg !== img) return;
      this.refReady = true;
      this.needRefFit = true;
      msg.hidden = true;
      this.redraw();
    };
    img.onerror = () => { if (this.refImg === img) msg.textContent = "Foto ref gagal dimuat"; };
    img.src = `/api/items/${id}/ref?f=${encodeURIComponent(baseName(st.ref))}`;
  },

  navOrder() { return List.ordered().map((x) => x.item_id); },

  updateNav() {
    const o = this.navOrder();
    const i = o.indexOf(this.id);
    const t = $("nav-title");
    t.replaceChildren();
    if (this.st) {
      t.append(el("strong", { text: this.st.meta.uid || `#${this.id}` }),
        el("span", { class: "muted", text: i >= 0 ? ` ${i + 1}/${o.length} ` : " " }),
        statusBadge(this.st.status));
    }
    $("btn-prev").disabled = i <= 0;
    $("btn-next").disabled = i < 0 || i >= o.length - 1;
  },

  canLeave() {
    if (this.mode === "editpoly" && this.polyDirty) {
      UI.info("Simpan (Enter) atau batalkan (Esc) edit polygon dulu.");
      return false;
    }
    if (this.mode === "align" && this.pairs.length) {
      UI.info("Hitung atau batalkan (Esc) penyelarasan manual dulu.");
      return false;
    }
    return true;
  },

  go(delta) {
    if (!this.canLeave()) return;
    const o = this.navOrder();
    const i = o.indexOf(this.id);
    const j = i + delta;
    if (i < 0 || j < 0 || j >= o.length) {
      UI.info(delta < 0 ? "Sudah di foto pertama." : "Sudah di foto terakhir.");
      return;
    }
    location.hash = `#/foto/${o[j]}`;
  },

  async markDoneAndNext() {
    if (!this.st || !this.canLeave()) return;
    if (this.st.status !== "selesai" && this.st.status !== "sudah_diekspor") {
      if (!this.guardEditable()) return;
      if (!this.confirmIncomplete()) return;
      const r = await this.mutate("POST", "/status", { status: "selesai" });
      if (!r) return;
    }
    const id = this.id;
    await List.fetch();
    if (this.id !== id) return;
    const o = List.ordered();
    const i = o.findIndex((x) => x.item_id === id);
    const after = o.slice(i + 1).concat(o.slice(0, Math.max(i, 0)));
    const next = after.find((x) => x.status === "perlu_perhatian" || x.status === "belum_dicek")
      || after.find((x) => x.status !== "selesai" && x.status !== "sudah_diekspor");
    if (next) {
      location.hash = `#/foto/${next.item_id}`;
    } else {
      UI.info("Semua foto sudah selesai.");
      location.hash = "#/";
    }
  },

  // Anotasi tanpa polygon tidak ikut diekspor, dan titik JSON tanpa anotasi berarti biji cacat
  // yang hilang dari ekspor: minta konfirmasi sebelum ditandai selesai.
  confirmIncomplete() {
    const st = this.st;
    const noPoly = typeof st.n_no_polygon === "number" ? st.n_no_polygon
      : st.annotations.filter((a) => !a.polygon).length;
    const fromPins = st.annotations.filter((a) => a.source === "pin").length;
    const nPins = typeof st.n_pins === "number" ? st.n_pins : null;
    const missing = nPins !== null ? Math.max(0, nPins - fromPins) : 0;
    if (!noPoly && !missing) return true;
    const lines = ["Foto ini belum lengkap:"];
    if (noPoly) lines.push(`• ${noPoly} anotasi tanpa polygon (tidak ikut diekspor)`);
    if (missing) {
      lines.push(`• ${missing} titik JSON tanpa anotasi di foto (${nPins} titik di JSON, ${fromPins} anotasi dari titik)`);
    }
    lines.push("", "Tetap tandai selesai?");
    return window.confirm(lines.join("\n"));
  },

  async reopen() {
    if (this.st && this.st.status === "sudah_diekspor") {
      if (!window.confirm("Foto ini sudah diekspor/diunggah. Setelah diedit, hapus versi lamanya di Roboflow lalu unggah ulang.")) return;
      await this.mutate("POST", "/status", { status: "selesai" });
      return;
    }
    await this.mutate("POST", "/status", { status: "belum_dicek" });
  },

  // ---------- perubahan data ----------

  editable() { return !!this.st && !NOT_EDITABLE.includes(this.st.status); },

  guardEditable() {
    if (!this.st) return false;
    if (this.st.status === "belum_diproses") {
      UI.showError("Foto belum diproses. Klik “Proses foto ini” di panel kanan dulu.");
      return false;
    }
    if (this.st.status === "pasangan_bermasalah") {
      UI.showError("Pasangan file bermasalah. Pilih ulang pasangan file di panel kanan dulu.");
      return false;
    }
    if (this.st.status === "sudah_diekspor") {
      UI.showError("Foto ini sudah diekspor dan hanya bisa dilihat. Klik “Buka untuk diedit lagi” bila perlu mengubahnya.");
      return false;
    }
    return true;
  },

  // Satu perubahan pada satu waktu; respons untuk foto lain (sudah pindah) hanya memperbarui daftar.
  async mutate(method, path, body) {
    if (Api.mutating) {
      UI.info("Tunggu, perubahan sebelumnya masih diproses.");
      return null;
    }
    const r = await Api.call(method, `/api/items/${this.id}${path}`, body, { mutate: true });
    if (!r) return null;
    if (r.item_id !== this.id) { List.updateItem(r); return null; }
    this.applyState(r);
    return r;
  },

  ann(aid) { return this.st ? this.st.annotations.find((a) => a.aid === aid) : null; },
  annPath(aid) { return `/annotations/${encodeURIComponent(aid)}`; },

  async movePoint(aid, x, y) {
    this.pendingPoint = { aid, x, y };
    this.redraw();
    await this.mutate("POST", this.annPath(aid) + "/point", { x, y });
    this.pendingPoint = null;
    this.redraw();
  },

  async refine(kind, x, y) {
    if (!this.guardEditable()) return;
    if (!this.sel) {
      UI.info("Pilih anotasi dulu, lalu Shift+klik (tambah area) atau Alt+klik (kurangi area).");
      return;
    }
    if (Api.mutating) { UI.info("Tunggu, perubahan sebelumnya masih diproses."); return; }
    this.pendingClick = { kind, x, y };
    this.redraw();
    await this.mutate("POST", this.annPath(this.sel) + "/refine", kind === "pos" ? { pos: [[x, y]] } : { neg: [[x, y]] });
    this.pendingClick = null;
    this.redraw();
  },

  // Membuang klik Shift/Alt tersimpan: kirim ulang titik yang sama (server mengosongkan klik tambahan).
  async resetRefine() {
    const a = this.ann(this.sel);
    if (!a || !(a.pos_extra.length || a.neg_extra.length)) return;
    if (!this.guardEditable()) return;
    if (Api.mutating) { UI.info("Tunggu, perubahan sebelumnya masih diproses."); return; }
    await this.movePoint(a.aid, a.point[0], a.point[1]);
  },

  async addAnnotation(x, y) {
    if (!this.guardEditable()) return;
    const cls = $("sel-new-class").value;
    if (!cls) { UI.showError("Pilih kelas untuk anotasi baru dulu."); return; }
    if (Api.mutating) { UI.info("Tunggu, perubahan sebelumnya masih diproses."); return; }
    const before = new Set(this.st.annotations.map((a) => a.aid));
    this.pendingClick = { kind: "add", x, y };
    this.redraw();
    const r = await this.mutate("POST", "/annotations", { x, y, class_name: cls });
    this.pendingClick = null;
    if (!r) { this.redraw(); return; }
    const added = r.annotations.find((a) => !before.has(a.aid));
    this.setMode("normal");
    if (added) this.select(added.aid, false);
  },

  async deleteSelected() {
    if (this.mode !== "normal") return;
    if (!this.sel) { UI.info("Tidak ada anotasi terpilih."); return; }
    if (!this.guardEditable()) return;
    const aid = this.sel;
    const r = await this.mutate("DELETE", this.annPath(aid));
    if (r) UI.info(`Anotasi ${aid} dihapus.`);
  },

  async changeClass(name) {
    const a = this.ann(this.sel);
    if (!a || a.class_name === name) return;
    if (!this.guardEditable()) { this.renderSelected(); return; }
    const r = await this.mutate("PATCH", this.annPath(a.aid), { class_name: name });
    if (!r) this.renderSelected();
  },

  async savePoly() {
    if (!this.polyDirty) { this.setMode("normal"); return; }
    const poly = this.editPoly.map((v) => Math.round(v * 10) / 10);
    const r = await this.mutate("PATCH", this.annPath(this.sel), { polygon: poly });
    if (r) this.setMode("normal");
  },

  async computeAlign() {
    const done = this.pairs.filter((q) => q.r && q.p);
    if (done.length < 4) { UI.showError("Minimal 4 pasangan titik lengkap (ref dan foto)."); return; }
    if (this.st.annotations.length && !window.confirm(
      "Penyelarasan manual akan membuat ulang semua anotasi foto ini dari titik JSON. " +
      "Koreksi yang sudah dibuat pada foto ini akan hilang. Lanjutkan?")) return;
    const pairs = done.map((q) => [q.r[0], q.r[1], q.p[0], q.p[1]]);
    const r = await this.mutate("POST", "/align/manual", { pairs });
    if (!r) return;
    this.setMode("normal");
    UI.info(`Penyelarasan manual dipakai (${r.align.n_inliers} inlier). Anotasi dibuat ulang.`);
  },

  async savePair() {
    const body = {};
    const pick = { photo: "sel-pair-photo", ref: "sel-pair-ref", json: "sel-pair-json" };
    for (const [k, id] of Object.entries(pick)) if ($(id).value) body[k] = $(id).value;
    if (!Object.keys(body).length) { UI.info("Pilih minimal satu file yang ingin diganti."); return; }
    const r = await this.mutate("POST", "/pair", body);
    if (r) {
      UI.info(r.status === "belum_diproses"
        ? "Pasangan disimpan. Klik “Proses foto ini” untuk memproses."
        : "Pasangan disimpan, tetapi masih bermasalah.");
    }
  },

  // ---------- mode ----------

  setMode(m) {
    if (this.mode === "editpoly" && m !== "editpoly") {
      this.editPoly = null; this.editPath = null; this.polyDirty = false;
    }
    if (m !== "align") this.pairs = [];
    this.mode = m;
    this.renderModebar();
    $("btn-add").setAttribute("aria-pressed", m === "add" ? "true" : "false");
    $("btn-align").setAttribute("aria-pressed", m === "align" ? "true" : "false");
    $("btn-editpoly").setAttribute("aria-pressed", m === "editpoly" ? "true" : "false");
    this._cursor = "";
    this.pv.cv.style.cursor = m === "add" || m === "align" ? "crosshair" : "";
    this.rv.cv.style.cursor = m === "align" ? "crosshair" : "";
    this.redraw();
  },

  startAdd() {
    if (!this.guardEditable()) return;
    if (this.mode === "add") { this.setMode("normal"); return; }
    if (!this.canLeave()) return;
    this.setMode("add");
  },

  startEditPoly() {
    if (!this.guardEditable()) return;
    if (this.mode === "editpoly") { this.setMode("normal"); return; }
    if (!this.canLeave()) return;
    const a = this.ann(this.sel);
    if (!a) { UI.info("Pilih anotasi dulu."); return; }
    if (!a.polygon) {
      UI.info("Anotasi ini belum punya polygon. Geser titiknya atau Shift+klik untuk segmentasi ulang.");
      return;
    }
    this.setMode("editpoly");
    this.editPoly = a.polygon.slice();
    this.editPath = Geo.path(this.editPoly);
    this.polyDirty = false;
    this.renderModebar();
  },

  startAlign() {
    if (!this.st) return;
    if (this.mode === "align") { this.cancelMode(); return; }
    if (this.st.status === "sudah_diekspor") { this.guardEditable(); return; }
    if (this.st.status === "pasangan_bermasalah") {
      UI.showError("Pasangan file bermasalah, perbaiki pasangan dulu.");
      return;
    }
    if (!this.st.json) { UI.showError("File JSON tidak ada, penyelarasan manual tidak bisa dilakukan."); return; }
    if (!this.canLeave()) return;
    this.setShowRef(true);
    this.setMode("align");
  },

  cancelMode() { this.setMode("normal"); },

  escape() {
    if (this.drag) return;
    if (this.mode !== "normal") this.cancelMode();
    else if (this.sel) this.select(null, false);
  },

  onEnter() {
    if (this.mode === "editpoly") this.savePoly();
    else if (this.mode === "align") this.computeAlign();
    else if (this.mode === "normal") this.markDoneAndNext();
  },

  modeAction(act) {
    if (act === "cancel") this.cancelMode();
    else if (act === "save-poly") this.savePoly();
    else if (act === "compute") this.computeAlign();
    else if (act === "undo-pair") this.undoPairPoint();
  },

  addPairPoint(side, x, y) {
    let last = this.pairs[this.pairs.length - 1];
    if (!last || (last.r && last.p)) {
      last = { r: null, p: null, lastSide: null };
      this.pairs.push(last);
    }
    last[side] = [x, y];
    last.lastSide = side;
    this.renderModebar();
    this.redraw();
  },

  undoPairPoint() {
    const last = this.pairs[this.pairs.length - 1];
    if (!last) return;
    if (last.r && last.p) {
      last[last.lastSide] = null;
      last.lastSide = last.r ? "r" : "p";
    } else {
      this.pairs.pop();
    }
    this.renderModebar();
    this.redraw();
  },

  setShowRef(on) {
    if (!on && this.mode === "align") { UI.info("Mode selaraskan manual membutuhkan panel ref."); return; }
    this.showRef = on;
    $("ref-pane").hidden = !on;
    $("btn-ref").setAttribute("aria-pressed", on ? "true" : "false");
    if (on) this.ensureRef();
    this.redraw();
  },

  toggleRef() { this.setShowRef(!this.showRef); },

  fit() {
    this.needFit = true;
    this.needRefFit = true;
    this.redraw();
  },

  select(aid, center) {
    if (this.mode === "editpoly" && aid !== this.sel) {
      UI.info("Selesaikan edit polygon dulu (Enter) atau batalkan (Esc).");
      return;
    }
    this.sel = aid || null;
    if (center && this.sel) {
      const a = this.ann(this.sel);
      const g = this.geom.get(this.sel);
      const cx = g.bbox ? (g.bbox[0] + g.bbox[2]) / 2 : a.point[0];
      const cy = g.bbox ? (g.bbox[1] + g.bbox[3]) / 2 : a.point[1];
      this.pv.centerOn(cx, cy, 1.5);
      const pin = this.pinFor(this.sel);
      if (this.showRef && pin && this.rv.ready()) this.rv.centerOn(pin.x, pin.y, 1.2);
    }
    this.renderSelected();
    this.highlightRow(!center);
    this.redraw();
  },

  pinFor(aid) {
    if (!aid || aid[0] !== "p") return null;
    const idx = Number(aid.slice(1));
    return this.pins.find((p) => p.index === idx) || null;
  },

  // ---------- mouse ----------

  pointOf(a) {
    if (this.drag && this.drag.aid === a.aid && this.drag.moved) return [this.drag.x, this.drag.y];
    if (this.pendingPoint && this.pendingPoint.aid === a.aid) return [this.pendingPoint.x, this.pendingPoint.y];
    return a.point;
  },

  hitPoint(sx, sy) {
    if (!this.st) return null;
    const v = this.pv;
    let best = null, bd = HIT_PX * HIT_PX;
    for (const a of this.st.annotations) {
      const dx = v.toScreenX(a.point[0]) - sx, dy = v.toScreenY(a.point[1]) - sy;
      const d = dx * dx + dy * dy;
      if (d < bd || (d === bd && a.aid === this.sel)) { bd = d; best = a.aid; }
    }
    return best;
  },

  hitPoly(x, y) {
    if (!this.st) return null;
    let best = null, ba = Infinity;
    for (const a of this.st.annotations) {
      const g = this.geom.get(a.aid);
      if (!g.bbox) continue;
      const b = g.bbox;
      if (x < b[0] || x > b[2] || y < b[1] || y > b[3]) continue;
      if (g.area < ba && Geo.pointInPoly(x, y, a.polygon)) { ba = g.area; best = a.aid; }
    }
    return best;
  },

  hitVertex(sx, sy) {
    const p = this.editPoly;
    if (!p) return -1;
    const v = this.pv;
    let best = -1, bd = VERTEX_PX * VERTEX_PX;
    for (let i = 0; i < p.length; i += 2) {
      const dx = v.toScreenX(p[i]) - sx, dy = v.toScreenY(p[i + 1]) - sy;
      const d = dx * dx + dy * dy;
      if (d < bd) { bd = d; best = i; }
    }
    return best;
  },

  // Sisi polygon terdekat (dalam EDGE_PX) → { at: indeks sisipan dalam array datar, x, y } di koordinat foto.
  hitEdge(sx, sy) {
    const p = this.editPoly;
    if (!p) return null;
    const v = this.pv, n = p.length / 2;
    let best = null, bd = EDGE_PX * EDGE_PX;
    for (let k = 0; k < n; k++) {
      const ax = v.toScreenX(p[2 * k]), ay = v.toScreenY(p[2 * k + 1]);
      const j = (k + 1) % n;
      const bx = v.toScreenX(p[2 * j]), by = v.toScreenY(p[2 * j + 1]);
      const dx = bx - ax, dy = by - ay, len2 = dx * dx + dy * dy;
      if (!len2) continue;
      const t = Math.max(0, Math.min(1, ((sx - ax) * dx + (sy - ay) * dy) / len2));
      const qx = ax + t * dx, qy = ay + t * dy;
      const d = (sx - qx) ** 2 + (sy - qy) ** 2;
      if (d < bd) {
        bd = d;
        const [ix, iy] = v.toImage(qx, qy);
        best = { at: 2 * (k + 1), x: ix, y: iy };
      }
    }
    return best;
  },

  setEditPoly(p) {
    this.editPoly = p;
    this.editPath = Geo.path(p);
    this.polyDirty = true;
    this.renderModebar();
    this.redraw();
  },

  removeVertex(i) {
    if (this.editPoly.length / 2 <= MIN_VERTICES) { UI.info(`Polygon minimal ${MIN_VERTICES} simpul.`); return; }
    const p = this.editPoly.slice();
    p.splice(i, 2);
    this.setEditPoly(p);
  },

  dragVertex(i) {
    const v = this.pv;
    trackDrag(v.cv, (mx, my) => {
      const [ix, iy] = v.toImage(mx, my);
      this.editPoly[i] = ix;
      this.editPoly[i + 1] = iy;
      this.editPath = Geo.path(this.editPoly);
      this.polyDirty = true;
      this.redraw();
    }, () => {});
  },

  // Mode edit polygon: seret simpul; Alt/Ctrl+klik simpul = hapus; klik pada sisi = tambah simpul lalu seret.
  editPolyDown(e, sx, sy) {
    const i = this.hitVertex(sx, sy);
    if (i >= 0) {
      e.preventDefault();
      if (e.altKey || e.ctrlKey) this.removeVertex(i);
      else this.dragVertex(i);
      return;
    }
    const edge = this.hitEdge(sx, sy);
    if (!edge) return;
    e.preventDefault();
    const p = this.editPoly.slice();
    p.splice(edge.at, 0, edge.x, edge.y);
    this.setEditPoly(p);
    this.dragVertex(edge.at % p.length);
  },

  photoContext(e) {
    if (this.mode !== "editpoly") return;
    e.preventDefault();
    const [sx, sy] = localPos(this.pv.cv, e);
    const i = this.hitVertex(sx, sy);
    if (i >= 0) this.removeVertex(i);
  },

  photoDown(e, sx, sy) {
    if (!this.st) return;
    const v = this.pv;
    const [x, y] = v.toImage(sx, sy);
    if (this.mode === "align") { e.preventDefault(); this.addPairPoint("p", x, y); return; }
    if (this.mode === "add") { e.preventDefault(); this.addAnnotation(x, y); return; }
    if (this.mode === "editpoly") { this.editPolyDown(e, sx, sy); return; }
    if (e.shiftKey || e.altKey) {
      e.preventDefault();
      this.refine(e.shiftKey ? "pos" : "neg", x, y);
      return;
    }
    const hp = this.hitPoint(sx, sy);
    if (hp) {
      if (hp !== this.sel) this.select(hp, false);
      if (!this.editable() || Api.mutating) return;
      e.preventDefault();
      const a = this.ann(hp);
      this.drag = { aid: hp, x: a.point[0], y: a.point[1], sx, sy, moved: false };
      trackDrag(v.cv, (mx, my) => {
        const d = this.drag;
        if (!d) return;
        if (!d.moved && Math.hypot(mx - d.sx, my - d.sy) < 3) return;
        d.moved = true;
        [d.x, d.y] = v.toImage(mx, my);
        this.redraw();
      }, () => {
        const d = this.drag;
        this.drag = null;
        if (d && d.moved) this.movePoint(d.aid, d.x, d.y);
        else this.redraw();
      });
      return;
    }
    this.select(this.hitPoly(x, y), false);
  },

  // Area kosong di foto: mode normal, tanpa Shift/Alt, tidak mengenai titik maupun polygon.
  photoEmpty(e, sx, sy) {
    if (!this.st || this.mode !== "normal" || (e && (e.shiftKey || e.altKey))) return false;
    if (this.hitPoint(sx, sy)) return false;
    const [x, y] = this.pv.toImage(sx, sy);
    return !this.hitPoly(x, y);
  },

  refEmpty(sx, sy) {
    return this.mode !== "align" && !this.hitPin(sx, sy);
  },

  photoHover(sx, sy) {
    if (this.drag || !this.st || this.mode === "add" || this.mode === "align") return;
    let cur = "";
    if (this.mode === "editpoly") {
      if (this.hitVertex(sx, sy) >= 0) cur = "move";
      else if (this.hitEdge(sx, sy)) cur = "copy";
    } else if (this.hitPoint(sx, sy)) {
      cur = this.editable() ? "move" : "pointer";
    } else {
      const [x, y] = this.pv.toImage(sx, sy);
      cur = this.hitPoly(x, y) ? "pointer" : "grab";
    }
    if (cur !== this._cursor) { this._cursor = cur; this.pv.cv.style.cursor = cur; }
  },

  hitPin(sx, sy) {
    const v = this.rv;
    let best = null, bd = PIN_PX * PIN_PX;
    for (const p of this.pins) {
      const dx = v.toScreenX(p.x) - sx, dy = v.toScreenY(p.y) - sy;
      const d = dx * dx + dy * dy;
      if (d < bd) { bd = d; best = p; }
    }
    return best;
  },

  refDown(e, sx, sy) {
    const [x, y] = this.rv.toImage(sx, sy);
    if (this.mode === "align") {
      e.preventDefault();
      if (!this.refBlank) { this.addPairPoint("r", x, y); return; }
      // Tanpa foto ref hanya titik JSON yang bermakna: klik harus mengenai titik, lalu dikunci ke titik itu.
      const p = this.hitPin(sx, sy);
      if (p) this.addPairPoint("r", p.x, p.y);
      else UI.info("Klik tepat pada salah satu titik JSON di kanvas kiri.");
      return;
    }
    const pin = this.hitPin(sx, sy);
    if (!pin) return;
    const aid = `p${pin.index}`;
    if (this.ann(aid)) this.select(aid, true);
    else UI.info(`Titik #${pin.index} tidak punya anotasi di foto (dihapus atau belum diproses).`);
  },

  refHover(sx, sy) {
    if (this.mode === "align") return;
    this.rv.cv.style.cursor = this.hitPin(sx, sy) ? "pointer" : this.mode === "normal" ? "grab" : "";
  },
};
