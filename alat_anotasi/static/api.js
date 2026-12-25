"use strict";
// Label, warna, pesan, dan pembungkus fetch yang dipakai semua halaman.

const STATUS_LABEL = {
  belum_diproses: "Belum diproses",
  perlu_perhatian: "Perlu perhatian",
  belum_dicek: "Belum dicek",
  selesai: "Selesai",
  sudah_diekspor: "Sudah diekspor",
  pasangan_bermasalah: "Pasangan bermasalah",
};
const STATUS_ORDER = ["perlu_perhatian", "belum_dicek", "belum_diproses", "pasangan_bermasalah", "selesai", "sudah_diekspor"];

const FLAG_LABEL = {
  di_luar_foto: "Di luar foto",
  tumpang_tindih: "Tumpang tindih",
  mask_terlalu_kecil: "Mask terlalu kecil",
  mask_terlalu_besar: "Mask terlalu besar",
  mask_kosong: "Mask kosong",
  titik_di_latar: "Titik di latar",
  penyelarasan_meragukan: "Penyelarasan meragukan",
  uid_tidak_cocok: "UID tidak cocok",
  uid_diabaikan: "UID diabaikan (dipasangkan manual)",
  json_rusak: "JSON rusak",
  ref_tidak_ada: "Ref tidak ada",
  json_tidak_ada: "JSON tidak ada",
  foto_tidak_ada: "Foto tidak ada",
};

const statusLabel = (s) => STATUS_LABEL[s] || s;
const flagLabel = (f) => FLAG_LABEL[f] || f;
const NOT_EDITABLE = ["belum_diproses", "pasangan_bermasalah", "sudah_diekspor"];

// Warna jenuh/kontras yang terbaca di atas biji krem/hijau; merah disisihkan untuk tanda flag.
const PALETTE = ["#00e5ff", "#ff2bd6", "#2f6bff", "#ff8c1a", "#b277ff", "#39ff14",
  "#ffe600", "#ffffff", "#ffa3d1", "#00a3a3", "#111111", "#8fa3ff"];

const Classes = {
  list: [],
  byName: new Map(),
  set(classes) {
    const key = JSON.stringify(classes);
    if (key === this._key) return;
    this._key = key;
    this.list = classes.slice();
    this.byName.clear();
    this.list.forEach((c, i) => {
      const hex = PALETTE[i % PALETTE.length];
      this.byName.set(c.class_name, {
        code: c.code, stroke: hex, fill: rgba(hex, 0.22), fillSel: rgba(hex, 0.38),
        outline: isDark(hex) ? "rgba(255,255,255,0.9)" : "rgba(0,0,0,0.85)",
      });
    });
  },
  color(name) {
    return this.byName.get(name) || FALLBACK_COLOR;
  },
};
const FALLBACK_COLOR = {
  code: "?", stroke: "#d0d0d0", fill: "rgba(208,208,208,0.22)", fillSel: "rgba(208,208,208,0.38)",
  outline: "rgba(0,0,0,0.85)",
};

function rgba(hex, a) {
  const n = parseInt(hex.slice(1), 16);
  return `rgba(${n >> 16},${(n >> 8) & 255},${n & 255},${a})`;
}

function isDark(hex) {
  const n = parseInt(hex.slice(1), 16);
  return 0.2126 * (n >> 16) + 0.7152 * ((n >> 8) & 255) + 0.0722 * (n & 255) < 90;
}

// el("div", {class: "x", onclick: fn}, "teks", anak) — teks selalu lewat textContent.
function el(tag, attrs, ...children) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k === "class") e.className = v;
    else if (k === "text") e.textContent = v;
    else e.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children) {
    if (c === null || c === undefined || c === false) continue;
    e.append(c instanceof Node ? c : String(c));
  }
  return e;
}

function statusBadge(status) {
  return el("span", { class: `badge st-${status}`, text: statusLabel(status) });
}

function baseName(p) {
  return p ? String(p).split(/[\\/]/).pop() : "";
}

const UI = {
  showError(msg) { this._banner(msg, "error", 0); },
  info(msg) { this._banner(msg, "info", 3500); },
  _banner(msg, kind, ttl) {
    const box = document.getElementById("messages");
    for (const b of box.children) {
      if (b.dataset.msg === msg) b.remove();
    }
    const close = el("button", { type: "button", class: "close", title: "Tutup", "aria-label": "Tutup", text: "×" });
    const b = el("div", { class: `banner ${kind}`, role: kind === "error" ? "alert" : "status" },
      el("span", { text: msg }), close);
    b.dataset.msg = msg;
    close.addEventListener("click", () => b.remove());
    box.append(b);
    while (box.children.length > 4) box.firstElementChild.remove();
    if (ttl) setTimeout(() => b.remove(), ttl);
  },
  updateBusy() {
    const on = Api.pending > 0;
    document.getElementById("busy").hidden = !on;
    document.body.classList.toggle("is-busy", on);
  },
};

function errorText(status, data) {
  const d = data && data.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d)) return "Data tidak valid: " + d.map((x) => x.msg || JSON.stringify(x)).join("; ");
  if (status === 404) return "Tidak ditemukan";
  return `Galat server (HTTP ${status})`;
}

const Api = {
  pending: 0,
  mutating: false,
  // Mengembalikan data JSON, atau null bila gagal (pesan sudah ditampilkan kecuali quiet).
  // mutate: hanya satu perubahan boleh berjalan; panggilan kedua diabaikan.
  // silent: tidak menyalakan indikator sibuk (untuk polling).
  async call(method, url, body, opts = {}) {
    if (opts.mutate) {
      if (this.mutating) return null;
      this.mutating = true;
    }
    if (!opts.silent) { this.pending++; UI.updateBusy(); }
    try {
      const init = { method, headers: {} };
      if (body !== undefined) {
        init.headers["Content-Type"] = "application/json";
        init.body = JSON.stringify(body);
      }
      const res = await fetch(url, init);
      const text = await res.text();
      let data = null;
      try { data = text ? JSON.parse(text) : null; } catch (e) { data = null; }
      if (!res.ok) {
        if (!opts.quiet) UI.showError(errorText(res.status, data));
        return null;
      }
      return data;
    } catch (e) {
      if (!opts.quiet) UI.showError("Server tidak dapat dihubungi. Pastikan aplikasi masih berjalan.");
      return null;
    } finally {
      if (opts.mutate) this.mutating = false;
      if (!opts.silent) { this.pending--; UI.updateBusy(); }
    }
  },
  get(url, opts) { return this.call("GET", url, undefined, opts); },
};

// Progres batch: polling GET /api/process tiap 2 detik hanya selama proses berjalan.
const Process = {
  state: null,
  timer: null,
  listeners: [],
  onChange(fn) { this.listeners.push(fn); },
  async start(ids) {
    const r = await Api.call("POST", "/api/process", ids ? { ids } : {}, { mutate: true });
    if (!r) return;
    if (!r.started) UI.info("Proses lain sedang berjalan. Tunggu sampai selesai.");
    // Batch yang sangat singkat bisa selesai sebelum polling pertama; tetap dianggap "baru selesai".
    this.state = Object.assign({}, this.state, { running: true });
    this.poll();
  },
  async poll() {
    clearTimeout(this.timer);
    this.timer = null;
    const wasRunning = !!(this.state && this.state.running);
    const p = await Api.get("/api/process", { silent: true, quiet: true });
    if (!p) return;
    this.state = p;
    const finished = wasRunning && !p.running;
    if (finished) {
      for (const e of p.errors || []) UI.showError(`Foto ${e.item_id} gagal diproses: ${e.message}`);
    }
    for (const fn of this.listeners) fn(p, finished);
    if (p.running) this.timer = setTimeout(() => this.poll(), 2000);
  },
};
