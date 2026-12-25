"use strict";
// Rute halaman (#/ dan #/foto/ID) dan pintasan keyboard editor.

function isTyping(t) {
  if (!t || !t.tagName) return false;
  if (t.isContentEditable) return true;
  if (t.tagName === "SELECT" || t.tagName === "TEXTAREA") return true;
  if (t.tagName === "INPUT") return !["checkbox", "radio", "button", "submit"].includes(t.type);
  return false;
}

// Enter/Spasi pada tombol, tautan, atau kontrol form harus mengaktifkan elemen itu
// (aksesibilitas keyboard), bukan pintasan editor.
function isControl(t) {
  return !!(t && t !== document.body && t.closest &&
    t.closest("button, a[href], input, select, textarea, summary, [role='button'], [contenteditable='true']"));
}

function route() {
  const m = location.hash.match(/^#\/foto\/(\d+)/);
  const inEditor = !!m;
  document.getElementById("view-list").hidden = inEditor;
  document.getElementById("view-editor").hidden = !inEditor;
  document.getElementById("editor-nav").hidden = !inEditor;
  document.body.classList.toggle("in-editor", inEditor);
  if (inEditor) {
    List.hide();
    Editor.open(Number(m[1]));
    document.title = `Foto ${m[1]} · Alat Anotasi`;
  } else {
    if (Editor.active) Editor.close();
    List.show();
    document.title = "Alat Anotasi";
  }
}

function setSpace(on) {
  Keys.space = on;
  document.body.classList.toggle("space-held", on);
}

document.addEventListener("keydown", (e) => {
  if (!Editor.active || isTyping(e.target)) return;
  if (e.ctrlKey || e.metaKey) return;
  if ((e.key === "Enter" || e.key === " ") && isControl(e.target)) return;
  const once = !e.repeat;
  switch (e.key) {
    case " ":
      e.preventDefault();
      setSpace(true);
      break;
    case "Alt":
      e.preventDefault(); // cegah menu browser aktif saat Alt+klik
      break;
    case "Enter":
      e.preventDefault();
      if (once) Editor.onEnter();
      break;
    case "ArrowLeft":
      e.preventDefault();
      if (once) Editor.go(-1);
      break;
    case "ArrowRight":
      e.preventDefault();
      if (once) Editor.go(1);
      break;
    case "Delete":
      e.preventDefault();
      if (once) Editor.deleteSelected();
      break;
    case "n":
    case "N":
      if (e.altKey) break;
      e.preventDefault();
      if (once) Editor.startAdd();
      break;
    case "r":
    case "R":
      if (e.altKey) break;
      e.preventDefault();
      if (once) Editor.toggleRef();
      break;
    case "f":
    case "F":
      if (e.altKey) break;
      e.preventDefault();
      Editor.fit();
      break;
    case "Escape":
      e.preventDefault();
      Editor.escape();
      break;
    default:
  }
});

document.addEventListener("keyup", (e) => {
  if (e.key === " ") {
    setSpace(false);
    if (Editor.active && !isControl(e.target)) e.preventDefault();
  } else if (e.key === "Alt" && Editor.active) {
    e.preventDefault();
  }
});

window.addEventListener("blur", () => setSpace(false));

// Tombol yang diklik dengan mouse (detail > 0) tidak menahan fokus, supaya Enter/Spasi
// berikutnya kembali menjadi pintasan editor. Fokus lewat Tab tetap utuh.
document.addEventListener("click", (e) => {
  const b = e.detail > 0 && e.target.closest ? e.target.closest("button") : null;
  if (b) b.blur();
});

List.init();
Editor.init();
window.addEventListener("hashchange", route);
route();
