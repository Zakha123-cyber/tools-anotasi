"""Uji ujung-ke-ujung dengan dataset asli dan SAM asli, tanpa menyentuh workspace/ atau dataset.

Pakai:  python tools/e2e_check.py (dengan .venv)
Butuh beberapa menit di CPU. Keluar dengan kode 1 jika ada yang gagal.
"""
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from alat_anotasi import config  # noqa: E402

PORT = 8799
BASE = f"http://127.0.0.1:{PORT}"
EXPECTED = {4: 31, 167: 53, 532: 95, 612: 108}
failures = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global failures
    failures += 0 if ok else 1
    print(f"{'PASS' if ok else 'FAIL'}: {name}" + (f" ({detail})" if detail else ""), flush=True)


def snapshot(root: Path) -> dict[str, tuple[int, int]]:
    return {str(p.relative_to(root)): (p.stat().st_size, p.stat().st_mtime_ns)
            for p in sorted(root.rglob("*")) if p.is_file()}


def main() -> int:
    ds = config.DATASET_ROOT
    before = snapshot(ds)
    print(f"Dataset: {len(before)} file dipantau", flush=True)
    tmp = Path(tempfile.mkdtemp(prefix="alat_e2e_"))
    ws, exp = tmp / "workspace", tmp / "export"
    proc = subprocess.Popen(
        [sys.executable, "-m", "alat_anotasi.server", "--no-browser", "--port", str(PORT),
         "--workspace", str(ws), "--export-dir", str(exp)], cwd=ROOT)
    try:
        with httpx.Client(base_url=BASE, timeout=120) as c:
            for _ in range(60):
                try:
                    if c.get("/api/items").status_code == 200:
                        break
                except httpx.HTTPError:
                    time.sleep(0.5)
            check("server hidup", c.get("/api/items").status_code == 200)
            check("proses dimulai", c.post("/api/process", json={}).json()["started"] is True)
            t0 = time.time()
            while True:
                p = c.get("/api/process").json()
                if not p["running"] or time.time() - t0 > 1200:
                    break
                time.sleep(2)
            check("proses selesai", not p["running"], f"{time.time() - t0:.0f} s")
            check("tanpa error batch", not p["errors"], str(p["errors"]))
            items = {i["item_id"]: i for i in c.get("/api/items").json()}
            check("4 foto", len(items) == 4, str(sorted(items)))
            got = {k: v["n_annotations"] for k, v in items.items()}
            check("jumlah anotasi 31/53/95/108", got == EXPECTED, str(got))
            r = c.post("/api/items/4/status", json={"status": "selesai"})
            check("SCN-0004 ditandai selesai", r.status_code == 200 and r.json()["status"] == "selesai")
            r = c.post("/api/export", json={"only_done": True}).json()
            out = Path(r["path"])
            check("ekspor ke folder sementara", exp in out.parents, str(out))
            check("ekspor: 1 image, 31 anotasi", (r["n_images"], r["n_annotations"]) == (1, 31), str(r))
            coco = json.loads((out / "train" / "_annotations.coco.json").read_text(encoding="utf-8"))
            check("train/_annotations.coco.json: 1 image, 31 anotasi",
                  (len(coco["images"]), len(coco["annotations"])) == (1, 31))
            pins = json.loads((ds / config.JSON_DIR / "SCN-0004_coords.json")
                              .read_text(encoding="utf-8-sig"))["pinpoints"]
            want = sorted({p["class_name"] for p in pins})
            have = [k["name"] for k in sorted(coco["categories"], key=lambda k: k["id"])]
            check("kategori = class_name JSON terurut", have == want, f"{have} vs {want}")
            fn = coco["images"][0]["file_name"]
            check("gambar tersalin", (out / "train" / fn).is_file(), fn)
    finally:
        proc.terminate()
        try:
            proc.wait(15)
        except subprocess.TimeoutExpired:
            proc.kill()
    after = snapshot(ds)
    check("dataset tidak berubah (daftar file, ukuran, mtime)", before == after)
    print(f"Folder sementara: {tmp}")
    print("HASIL: " + ("SEMUA PASS" if not failures else f"{failures} GAGAL"))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
