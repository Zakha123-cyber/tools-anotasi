"use strict";
// Editor: panel samping, bilah mode, dan bilah bantuan.

Object.assign(Editor, {
  renderSide() {
    const st = this.st;
    const badge = $("st-badge");
    badge.className = `badge st-${st ? st.status : "none"}`;
    badge.textContent = st ? statusLabel(st.status) : "";
    if (!st) {
      $("st-count").textContent = "";
      $("st-flags").replaceChildren();
      $("meta").replaceChildren();
      $("st-notice").hidden = true;
      $("sec-repair").hidden = true;
      this.renderSelected();
      this.renderAnnList();
      $("legend").replaceChildren();
      return;
    }
    const nFlag = st.annotations.filter((a) => a.flags.length).length;
    $("st-count").textContent = `${st.annotations.length} anotasi · ${nFlag} ber-flag`;
    $("st-flags").replaceChildren(...st.flags.map((f) => el("span", { class: "tag warn", text: flagLabel(f) })));
    this.renderNotice();
    this.renderRepair();
    const editable = this.editable();
    const exported = st.status === "sudah_diekspor";
    const done = st.status === "selesai" || exported;
    $("btn-done").disabled = !editable && !exported;
    $("btn-done").textContent = done ? "Ke foto berikutnya yang belum selesai (Enter)" : "Tandai selesai & berikutnya (Enter)";
    $("btn-undone").hidden = !done;
    $("btn-undone").textContent = exported ? "Buka untuk diedit lagi" : "Buka lagi untuk diedit";
    $("btn-add").disabled = !editable;
    $("btn-editpoly").disabled = !editable;
    $("btn-align").disabled = st.status === "pasangan_bermasalah" || exported || !st.json;
    this.renderMeta();
    this.renderNewClassOptions();
    this.renderSelected();
    this.renderAnnList();
    this.renderLegend();
  },

  renderNotice() {
    const st = this.st;
    const box = $("st-notice");
    if (!st) { box.hidden = true; return; }
    const p = Process.state;
    const parts = [];
    let kind = "warn";
    if (p && p.running) {
      kind = "info";
      parts.push(el("p", { text: `Sedang memproses foto ${Math.min(p.done + 1, p.total)} dari ${p.total}${p.current != null ? ` (ID ${p.current})` : ""}…` }));
    } else if (st.status === "sudah_diekspor") {
      const me = st.meta_export || {};
      const when = me.at ? me.at.replace("T", " ").slice(0, 16) : "";
      kind = "info";
      parts.push(el("p", { text: `Foto ini sudah diekspor${when ? ` (${when}${me.folder ? `, folder ${me.folder}` : ""})` : ""} dan hanya bisa dilihat. Klik “Buka untuk diedit lagi” bila perlu mengubahnya.` }));
    } else if (st.status === "belum_diproses") {
      parts.push(el("p", { text: "Foto ini belum diproses, jadi anotasi belum bisa diedit." }),
        st.ref ? null : el("p", { text: "Foto ref tidak ada: penyelarasan otomatis tidak bisa dilakukan. Pakai Selaraskan manual dengan titik JSON." }),
        el("div", { class: "btn-row" },
          el("button", { type: "button", class: "primary", "data-act": "process", text: "Proses foto ini" }),
          st.json ? el("button", { type: "button", "data-act": "align", text: "Selaraskan manual" }) : null));
    } else if (st.status === "pasangan_bermasalah") {
      kind = "error";
      parts.push(el("p", { text: `Pasangan file bermasalah (${st.flags.map(flagLabel).join(", ") || "tidak lengkap"}). Pilih ulang file di bawah, simpan, lalu proses.` }));
    } else if (st.flags.includes("penyelarasan_meragukan") && !st.ref) {
      parts.push(el("p", { text: "Foto ref tidak ada, jadi titik JSON belum dipindah ke foto. Klik Selaraskan manual, lalu bergantian klik satu titik JSON di kanvas kiri dan biji yang sama di foto (minimal 4 pasang, tersebar)." }),
        el("div", { class: "btn-row" },
          el("button", { type: "button", class: "primary", "data-act": "align", text: "Selaraskan manual" })));
    } else if (st.flags.includes("penyelarasan_meragukan")) {
      const reason = st.align && st.align.reason ? ` (${st.align.reason})` : "";
      parts.push(el("p", { text: `Penyelarasan meragukan${reason}. Cocokkan posisi titik dengan foto ref; jika meleset, pakai Selaraskan manual.` }),
        el("div", { class: "btn-row" },
          el("button", { type: "button", "data-act": "ref", text: "Tampilkan ref" }),
          el("button", { type: "button", "data-act": "align", text: "Selaraskan manual" })));
    }
    box.hidden = parts.length === 0;
    box.className = `notice ${kind}`;
    box.replaceChildren(...parts);
  },

  async renderRepair() {
    const st = this.st;
    const sec = $("sec-repair");
    sec.hidden = !st || st.status !== "pasangan_bermasalah";
    if (sec.hidden) return;
    if (!this.files) {
      const id = this.id;
      const f = await Api.get("/api/files");
      if (!f || this.id !== id) return;
      this.files = f;
    }
    const fill = (selId, names, current) => {
      const s = $(selId);
      s.replaceChildren(el("option", { value: "", text: `(tetap) ${baseName(current) || "tidak ada"}` }),
        ...names.map((n) => el("option", { value: n, text: n })));
    };
    fill("sel-pair-photo", this.files.photos, this.st.photo);
    fill("sel-pair-ref", this.files.refs, this.st.ref);
    fill("sel-pair-json", this.files.jsons, this.st.json);
  },

  renderMeta() {
    const st = this.st, m = st.meta || {}, al = st.align;
    const rows = [];
    const add = (k, v, cls) => { if (v !== undefined && v !== null && v !== "") rows.push(el("dt", { text: k }), el("dd", { class: cls, text: String(v) })); };
    add("UID", m.uid);
    add("Grade", m.grade);
    if (m.placed_beans != null || m.target_defect_beans != null) {
      add("Biji cacat (placed / target)", `${m.placed_beans ?? "—"} / ${m.target_defect_beans ?? "—"}`);
    }
    add("Split", m.rekomendasi_split);
    if (m.tray_group_id) add("Tray", `${m.tray_group_id} · step ${m.step_in_tray ?? "?"}${m.chain_length ? ` dari ${m.chain_length}` : ""}`);
    if (m.tray_orientation_deg != null) add("Orientasi tray", `${m.tray_orientation_deg}°`, m.tray_orientation_deg ? "warn" : "");
    if (al) {
      const method = al.method === "manual" ? "manual" : "otomatis";
      add("Penyelarasan", `${method} · ${al.n_inliers ?? "—"} inlier${al.n_good != null ? ` / ${al.n_good} cocok` : ""}`, al.ok ? "" : "warn");
      if (!al.ok && al.reason) add("Alasan", al.reason, "warn");
    } else {
      add("Penyelarasan", "belum ada");
    }
    if (st.photo_size) add("Ukuran foto", `${st.photo_size[0]} × ${st.photo_size[1]} px`);
    add("File foto", baseName(st.photo) || "tidak ada");
    add("Diperbarui", st.updated_at ? st.updated_at.replace("T", " ").slice(0, 19) : "");
    $("meta").replaceChildren(...rows);
  },

  renderNewClassOptions() {
    const s = $("sel-new-class");
    const keep = s.value;
    const key = Classes._key;
    if (s.dataset.key !== key) {
      s.dataset.key = key;
      s.replaceChildren(...Classes.list.map((c) => el("option", { value: c.class_name, text: `${c.code} — ${c.class_name}` })));
      if (keep && Classes.byName.has(keep)) s.value = keep;
    }
  },

  renderSelected() {
    const a = this.ann(this.sel);
    $("sel-empty").hidden = !!a;
    $("sel-body").hidden = !a;
    if (!a) return;
    const col = Classes.color(a.class_name);
    $("sel-swatch").style.background = col.stroke;
    $("sel-name").textContent = `${a.code} · ${a.aid}`;
    const s = $("sel-class");
    s.replaceChildren(...Classes.list.map((c) => el("option", { value: c.class_name, text: `${c.code} — ${c.class_name}` })));
    if (!Classes.byName.has(a.class_name)) s.append(el("option", { value: a.class_name, text: a.class_name }));
    s.value = a.class_name;
    const editable = this.editable();
    s.disabled = !editable;
    $("sel-flags").replaceChildren(...a.flags.map((f) => el("span", { class: "tag flag", text: flagLabel(f) })));
    const src = a.source === "manual" ? "ditambah manual" : "titik JSON";
    const nExtra = a.pos_extra.length + a.neg_extra.length;
    const extra = nExtra ? ` · klik tambahan +${a.pos_extra.length} / −${a.neg_extra.length}` : "";
    $("btn-reset-refine").disabled = !editable || !nExtra;
    $("sel-info").textContent = `${src} · titik (${Math.round(a.point[0])}, ${Math.round(a.point[1])})${extra}${a.polygon ? "" : " · tanpa polygon"}`;
    $("btn-delete").disabled = !editable;
    $("btn-editpoly2").disabled = !editable || !a.polygon;
  },

  renderAnnList() {
    const ul = $("ann-list");
    const st = this.st;
    if (!st) { ul.replaceChildren(); $("ann-count").textContent = ""; return; }
    const anns = this.onlyFlagged ? st.annotations.filter((a) => a.flags.length) : st.annotations;
    $("ann-count").textContent = `(${anns.length})`;
    ul.replaceChildren(...anns.map((a) => {
      const li = el("li", { class: `ann-row${a.aid === this.sel ? " sel" : ""}${a.flags.length ? " flagged" : ""}`, title: a.class_name },
        el("span", { class: "swatch", style: `background:${Classes.color(a.class_name).stroke}` }),
        el("span", { class: "code", text: a.code }),
        el("span", { class: "aid", text: a.aid }),
        el("span", { class: "desc" },
          el("span", { class: "name", text: a.class_name }),
          a.flags.length ? el("span", { class: "flags", text: a.flags.map(flagLabel).join(", ") }) : null));
      li.dataset.aid = a.aid;
      return li;
    }));
    if (!ul._bound) {
      ul._bound = true;
      ul.addEventListener("click", (e) => {
        const li = e.target.closest("li[data-aid]");
        if (li) this.select(li.dataset.aid, true);
      });
    }
    if (!anns.length) ul.append(el("li", { class: "muted small empty", text: this.onlyFlagged ? "Tidak ada anotasi ber-flag." : "Belum ada anotasi." }));
  },

  // scroll=true saat dipilih dari canvas, supaya baris terpilih terlihat di daftar.
  highlightRow(scroll) {
    const ul = $("ann-list");
    for (const li of ul.querySelectorAll("li.sel")) li.classList.remove("sel");
    if (!this.sel) return;
    const li = ul.querySelector(`li[data-aid="${CSS.escape(this.sel)}"]`);
    if (li) {
      li.classList.add("sel");
      if (scroll) {
        const top = li.offsetTop, bottom = top + li.offsetHeight;
        if (top < ul.scrollTop) ul.scrollTop = top;
        else if (bottom > ul.scrollTop + ul.clientHeight) ul.scrollTop = bottom - ul.clientHeight;
      }
    }
  },

  renderLegend() {
    const counts = new Map();
    for (const a of this.st.annotations) counts.set(a.class_name, (counts.get(a.class_name) || 0) + 1);
    $("legend").replaceChildren(...Classes.list.map((c) => el("li", { class: counts.get(c.class_name) ? "" : "absent" },
      el("span", { class: "swatch", style: `background:${Classes.color(c.class_name).stroke}` }),
      el("span", { class: "code", text: c.code }),
      el("span", { class: "name", text: c.class_name }),
      el("span", { class: "count", text: String(counts.get(c.class_name) || 0) }))));
  },

  renderModebar() {
    const bar = $("modebar");
    const text = $("mode-text");
    const acts = $("mode-actions");
    const btn = (act, label, cls) => el("button", { type: "button", "data-act": act, class: cls, text: label });
    bar.hidden = this.mode === "normal";
    bar.className = `modebar mode-${this.mode}`;
    if (this.mode === "add") {
      const cls = $("sel-new-class").value;
      const c = Classes.byName.get(cls);
      text.textContent = `Tambah anotasi: klik pada biji untuk membuat anotasi ${c ? c.code : ""} (${cls || "pilih kelas"}).`;
      acts.replaceChildren(btn("cancel", "Batal (Esc)"));
    } else if (this.mode === "editpoly") {
      const nv = this.editPoly ? this.editPoly.length / 2 : 0;
      text.textContent = `Edit polygon ${this.sel || ""} (${nv} simpul): seret simpul (kotak putih) ke tepi biji · ` +
        `klik sisi/bulatan kecil = tambah simpul · klik kanan atau Alt+klik simpul = hapus simpul.`;
      acts.replaceChildren(btn("save-poly", "Simpan polygon (Enter)", "primary"), btn("cancel", "Batal (Esc)"));
    } else if (this.mode === "align") {
      const done = this.pairs.filter((q) => q.r && q.p).length;
      const last = this.pairs[this.pairs.length - 1];
      const refName = this.refBlank ? "titik JSON di kanvas kiri" : "titik di foto ref (kiri)";
      let next = `klik satu ${refName}`;
      if (last && last.r && !last.p) next = `klik ${this.refBlank ? "biji" : "titik"} yang sama di foto (kanan) untuk pasangan ${this.pairs.length}`;
      else if (last && last.p && !last.r) next = `klik ${this.refBlank ? "titik JSON yang sama di kanvas kiri" : "titik yang sama di foto ref"} untuk pasangan ${this.pairs.length}`;
      text.textContent = `Selaraskan manual: ${done} pasangan lengkap (minimal 4). Berikutnya: ${next}.`;
      const compute = btn("compute", "Hitung (Enter)", "primary");
      compute.disabled = done < 4;
      const undo = btn("undo-pair", "Hapus titik terakhir");
      undo.disabled = !this.pairs.length;
      acts.replaceChildren(compute, undo, btn("cancel", "Batal (Esc)"));
    } else {
      text.textContent = "";
      acts.replaceChildren();
    }
  },

  renderHelp() {
    const items = [
      ["Roda", "zoom"], ["Tengah / Spasi+seret", "geser"],
      ["Seret area kosong", "geser"], ["Dua jari (touchpad)", "geser, cubit: zoom"], ["Klik", "pilih"], ["Seret titik", "pindah titik"],
      ["Shift+klik", "tambah area"], ["Alt+klik", "kurangi area"], ["N lalu klik", "anotasi baru"],
      ["Delete", "hapus"], ["R", "ref"], ["F", "pas layar"], ["Enter", "selesai & berikutnya"],
      ["← / →", "foto lain"], ["Esc", "batal"],
    ];
    $("helpbar").replaceChildren(...items.map(([k, v]) => el("span", { class: "hint" }, el("kbd", { text: k }), ` ${v}`)));
  },
});
