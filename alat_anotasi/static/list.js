"use strict";
// Halaman daftar foto: tabel, filter status, kelompok per tray, proses batch, ekspor.

const PREF_KEY = "alat_anotasi.list";

const List = {
  items: [],
  loaded: false,
  filter: "all",
  group: true,
  visible: false,

  init() {
    try {
      const p = JSON.parse(localStorage.getItem(PREF_KEY) || "{}");
      if (typeof p.filter === "string") this.filter = p.filter;
      if (typeof p.group === "boolean") this.group = p.group;
    } catch (e) { /* penyimpanan browser tidak tersedia: pakai bawaan */ }
    const chk = document.getElementById("chk-group");
    chk.checked = this.group;
    chk.addEventListener("change", () => { this.group = chk.checked; chk.blur(); this.savePrefs(); this.render(); });
    document.getElementById("btn-process-all").addEventListener("click", () => Process.start());
    document.getElementById("btn-export").addEventListener("click", () => this.exportData());
    Process.onChange((p, finished) => this.onProcess(p, finished));
  },

  savePrefs() {
    try { localStorage.setItem(PREF_KEY, JSON.stringify({ filter: this.filter, group: this.group })); } catch (e) { /* abaikan */ }
  },

  async fetch() {
    const r = await Api.get("/api/items");
    if (r) { this.items = r; this.loaded = true; }
    const b = await Api.get("/api/broken");
    if (Array.isArray(b)) this.showBroken(b);
    return r;
  },

  showBroken(list) {
    const box = document.getElementById("broken-box");
    box.replaceChildren(...list.map((b) => el("p", { class: "export-warn", text: `File status bermasalah: ${b.file} — ${b.error}` })));
    box.hidden = list.length === 0;
  },

  // Urutan yang sama dipakai tabel dan navigasi ←/→ di editor.
  ordered() {
    const a = this.items.slice();
    if (this.group) {
      a.sort((p, q) => {
        const tp = p.tray_group_id || "￿", tq = q.tray_group_id || "￿";
        if (tp !== tq) return tp < tq ? -1 : 1;
        const sp = p.step_in_tray ?? 1e9, sq = q.step_in_tray ?? 1e9;
        return sp - sq || p.item_id - q.item_id;
      });
    } else {
      a.sort((p, q) => p.item_id - q.item_id);
    }
    return a;
  },

  updateItem(st) {
    const it = this.items.find((x) => x.item_id === st.item_id);
    if (!it) return;
    it.status = st.status;
    it.flags = st.flags;
    it.n_annotations = st.annotations.length;
    it.n_flagged = st.annotations.filter((a) => a.flags.length).length;
    it.inliers = st.align ? st.align.n_inliers : null;
    it.n_no_polygon = st.n_no_polygon;
    it.n_pins = st.n_pins;
  },

  async show() {
    this.visible = true;
    // Samakan dengan isi folder dataset (file yang baru ditambah/dihapus); bila gagal, daftar tetap dimuat.
    await Api.call("POST", "/api/rescan", {}, { quiet: true });
    await this.fetch();
    if (this.visible) this.render();
    Process.poll();
  },

  hide() { this.visible = false; },

  render() {
    const counts = {};
    for (const it of this.items) counts[it.status] = (counts[it.status] || 0) + 1;
    const chips = document.getElementById("status-filter");
    chips.replaceChildren();
    const mk = (key, label, n) => {
      const b = el("button", {
        type: "button", class: `chip${this.filter === key ? " on" : ""}${n ? "" : " empty"}`,
        "aria-pressed": this.filter === key ? "true" : "false",
      }, label, el("span", { class: "count", text: String(n) }));
      b.addEventListener("click", () => { this.filter = key; this.savePrefs(); this.render(); });
      chips.append(b);
    };
    mk("all", "Semua", this.items.length);
    for (const s of STATUS_ORDER) mk(s, statusLabel(s), counts[s] || 0);

    const rows = this.ordered().filter((it) => this.filter === "all" || it.status === this.filter);
    const tbody = document.querySelector("#items tbody");
    tbody.replaceChildren();
    let lastTray;
    for (const it of rows) {
      const tray = it.tray_group_id || null;
      if (this.group && tray !== lastTray) {
        lastTray = tray;
        const inTray = this.items.filter((x) => (x.tray_group_id || null) === tray);
        const done = inTray.filter((x) => (x.status === "selesai" || x.status === "sudah_diekspor")).length;
        tbody.append(el("tr", { class: "group" }, el("td", {
          colspan: "9", text: `${tray || "Tanpa tray"} · ${inTray.length} foto · ${done} selesai`,
        })));
      }
      tbody.append(this.row(it));
    }
    const empty = document.getElementById("list-empty");
    empty.hidden = rows.length > 0;
    empty.textContent = this.items.length
      ? "Tidak ada foto dengan status ini."
      : "Belum ada foto. Periksa folder dataset lalu muat ulang halaman.";
  },

  row(it) {
    const href = `#/foto/${it.item_id}`;
    const warnAlign = it.flags.includes("penyelarasan_meragukan");
    const tr = el("tr", { class: "item" },
      el("td", {}, el("a", { href, text: it.uid || `#${it.item_id}` })),
      el("td", { text: it.tray_group_id || "—" }),
      el("td", { text: it.step_in_tray ?? "—" }),
      el("td", { text: it.split || "—" }),
      el("td", { class: "num", text: String(it.n_annotations) }),
      el("td", { class: `num${it.n_flagged ? " warn" : ""}`, text: String(it.n_flagged) }),
      el("td", { class: `num${warnAlign ? " warn" : ""}`, text: it.inliers ?? "—" }),
      el("td", {}, statusBadge(it.status)),
      el("td", { class: "small muted", text: it.flags.map(flagLabel).join(", ") }),
    );
    tr.addEventListener("click", (e) => {
      if (e.target.closest("a")) return;
      location.hash = href;
    });
    return tr;
  },

  onProcess(p, finished) {
    const box = document.getElementById("process-box");
    const btn = document.getElementById("btn-process-all");
    btn.disabled = !!p.running;
    if (p.running) {
      box.hidden = false;
      const cur = p.current != null ? ` (ID ${p.current})` : "";
      document.getElementById("process-text").textContent =
        `Memproses foto ${Math.min(p.done + 1, p.total)} dari ${p.total}${cur}… Halaman boleh dibiarkan terbuka.`;
      document.getElementById("process-bar").style.width = p.total ? `${(100 * p.done) / p.total}%` : "0%";
    } else if (finished) {
      box.hidden = false;
      const nErr = (p.errors || []).length;
      document.getElementById("process-text").textContent = p.total
        ? `Selesai memproses ${p.total} foto${nErr ? `, ${nErr} gagal` : ""}.`
        : "Tidak ada foto yang perlu diproses.";
      document.getElementById("process-bar").style.width = "100%";
      setTimeout(() => { if (!(Process.state && Process.state.running)) box.hidden = true; }, 6000);
      if (this.visible) this.fetch().then(() => { if (this.visible) this.render(); });
    } else {
      box.hidden = true;
    }
  },

  async exportData() {
    const mode = document.getElementById("sel-export").value;
    const r = await Api.call("POST", "/api/export", { mode }, { mutate: true });
    if (!r) return;
    const box = document.getElementById("export-box");
    const close = el("button", { type: "button", class: "close", title: "Tutup", "aria-label": "Tutup", text: "×" });
    close.addEventListener("click", () => { box.hidden = true; });
    const summary = r.n_images
      ? `Ekspor selesai: ${r.n_images} foto, ${r.n_annotations} anotasi.`
      : mode === "baru"
        ? "Tidak ada foto yang diekspor: belum ada foto baru berstatus Selesai."
        : "Tidak ada foto yang diekspor: belum ada foto berstatus Selesai atau Sudah diekspor.";
    const marked = r.n_marked ? `${r.n_marked} foto ditandai “Sudah diekspor”.` : "";
    const nSkip = r.n_skipped_annotations || 0, nMiss = r.n_missing_photos || 0;
    const warns = [];
    if (nSkip) warns.push(`${nSkip} anotasi tanpa polygon dilewati (tidak ikut diekspor).`);
    if (nMiss) warns.push(`${nMiss} foto dilewati karena file fotonya tidak ditemukan.`);
    if ((r.mark_failed || []).length) {
      warns.push(`${r.mark_failed.length} foto gagal ditandai "Sudah diekspor" (ID ${r.mark_failed.map((f) => f.item_id).join(", ")}). Foto itu masih Selesai dan akan ikut ekspor baru berikutnya; ekspor ulang atau tandai manual.`);
    }
    if (r.n_broken) warns.push(`${r.n_broken} file status bermasalah tidak ikut diekspor.`);
    if (warns.length) warns.push("Rinciannya ada di export_report.txt di folder ekspor.");
    box.className = `box${warns.length ? " warn-box" : ""}`;
    box.setAttribute("role", warns.length ? "alert" : "status");
    box.replaceChildren(el("div", { class: "export-row" },
      el("div", {}, el("div", { text: summary }),
        marked ? el("div", { text: marked }) : null,
        ...warns.map((w) => el("p", { class: "export-warn", text: w })),
        el("div", { class: "small" }, "Lokasi: ", el("code", { class: "path", text: r.path }))),
      close));
    box.hidden = false;
    await this.fetch();
    if (this.visible) this.render();
  },
};
