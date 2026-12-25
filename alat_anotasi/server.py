import argparse
import json
import os
import threading
from dataclasses import asdict
from pathlib import Path
from datetime import datetime
from typing import Callable, Literal, Sequence

from fastapi import FastAPI, HTTPException
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from . import config, locks
from .align import homography_from_pairs
from .console import safe_console
from .export import export_coco
from .pairing import Triplet, check_triplet, scan_dataset
from .pinfile import PinFileError, load_pinfile
from .pipeline import (_recompute_flags, compute_status, init_state, needs_processing,
                       process_item, refresh_from_scan, resegment, unblock_if_possible,
                       untouched)
from .segment import Segmenter
from .store import Annotation, ItemState, StateFileError, Store

STATIC = Path(__file__).resolve().parent / "static"
LOCAL_HOSTS = ("127.0.0.1", "localhost")


class Point(BaseModel):
    x: float
    y: float


class Refine(BaseModel):
    pos: list[list[float]] = []
    neg: list[list[float]] = []


class Patch(BaseModel):
    class_name: str | None = None
    polygon: list[float] | None = None


class NewAnn(BaseModel):
    x: float
    y: float
    class_name: str


class Pairs(BaseModel):
    pairs: list[list[float]]


class PairBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    photo: str | None = None
    ref: str | None = None
    json_: str | None = Field(None, alias="json")


class StatusBody(BaseModel):
    status: str


class ProcessBody(BaseModel):
    ids: list[int] | None = None
    force: bool = False


class ExportBody(BaseModel):
    mode: Literal["baru", "ulang"] | None = None
    only_done: bool | None = None  # lama: true -> "baru", false -> "ulang"

    def resolved_mode(self) -> str:
        if self.mode is not None:
            return self.mode
        return "ulang" if self.only_done is False else "baru"


def _collect_classes(triplets: list[Triplet]) -> list[dict]:
    seen: dict[tuple[str, str], None] = {}
    for t in triplets:
        if t.json is None:
            continue
        try:
            for p in load_pinfile(t.json).pins:
                seen[(p.class_name, p.code)] = None
        except (PinFileError, OSError):
            continue
    return [{"class_name": n, "code": c} for n, c in sorted(seen)]


def _safe_name(name: str) -> bool:
    # ":" menolak nama relatif-drive Windows (C:x.png) dan alternate data stream (x.png:ads).
    return bool(name) and name not in (".", "..") and not any(
        s in name for s in ("/", "\\", "..", ":"))


def create_app(store: Store, dataset_root: Path,
               segmenter_factory: Callable[[], Segmenter],
               export_dir: Path | None = None,
               allowed_hosts: Sequence[str] = LOCAL_HOSTS,
               pid_alive: Callable[[int], bool] = locks.pid_alive) -> FastAPI:
    """allowed_hosts: nilai header Host yang diterima (port diabaikan); tes memakai "testserver".
    pid_alive: cek PID untuk kunci batch terminal (bisa diganti di tes)."""
    app = FastAPI(title="Alat Anotasi")
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(allowed_hosts))
    export_root = Path(export_dir) if export_dir is not None else None
    dataset_root = Path(dataset_root)
    lock = threading.RLock()
    start_lock = threading.Lock()
    seg_holder: list[Segmenter] = []
    classes: list[dict] = []
    progress = {"running": False, "done": 0, "total": 0, "current": None, "errors": []}
    batch_lock = store.root / locks.BATCH_LOCK
    pin_cache: dict[str, tuple] = {}

    def guard_batch() -> None:
        pid = locks.active_pid(batch_lock, pid_alive)
        if pid is not None:
            raise HTTPException(409, f"Batch terminal sedang berjalan (PID {pid}). Perubahan tidak bisa "
                                     "disimpan sampai batch selesai; tunggu, lalu muat ulang halaman.")

    def n_pins(st: ItemState) -> int | None:
        if not st.json:
            return None
        try:
            fs = Path(st.json).stat()
        except OSError:
            return None
        key = (fs.st_mtime_ns, fs.st_size)
        hit = pin_cache.get(st.json)
        if hit is not None and hit[0] == key:
            return hit[1]
        try:
            n = len(load_pinfile(Path(st.json)).pins)
        except (PinFileError, OSError):
            n = None
        pin_cache[st.json] = (key, n)
        return n

    def n_no_polygon(st: ItemState) -> int:
        return sum(1 for a in st.annotations if not a.polygon)

    def segmenter() -> Segmenter:
        with lock:
            if not seg_holder:
                seg_holder.append(segmenter_factory())
            return seg_holder[0]

    def rescan() -> dict:
        """Menyamakan daftar dengan isi folder dataset. Foto yang belum dikerjakan (lihat
        `untouched`) dibuat ulang bila pasangannya berubah, dan dihapus dari daftar bila semua
        filenya sudah tidak ada. Foto yang sudah punya anotasi tidak pernah diubah di sini."""
        n_new = n_updated = n_removed = 0
        with lock:
            triplets = scan_dataset(dataset_root)
            seen = set()
            for t in triplets:
                seen.add(t.item_id)
                try:
                    st = store.load(t.item_id)
                except (StateFileError, OSError):
                    continue  # file ada tetapi bermasalah: jangan ditimpa (lihat /api/broken)
                if st is None:
                    store.save(init_state(t))
                    n_new += 1
                    continue
                fresh = refresh_from_scan(st, t)
                if fresh is not None:
                    store.save(fresh)
                    n_updated += 1
                elif unblock_if_possible(st):
                    store.save(st)
                    n_updated += 1
            for st in store.all():
                if st.item_id not in seen and untouched(st):
                    store.delete(st.item_id)
                    n_removed += 1
            classes[:] = _collect_classes(triplets)
        return {"n_new": n_new, "n_updated": n_updated, "n_removed": n_removed}

    rescan()

    def get_state(item_id: int) -> ItemState:
        st = store.load(item_id)
        if st is None:
            raise HTTPException(404, "Foto tidak ditemukan")
        return st

    def reject_exported(st: ItemState) -> None:
        if st.status == "sudah_diekspor":
            raise HTTPException(400, "Foto sudah diekspor dan hanya bisa dilihat. "
                                     "Klik 'Buka untuk diedit lagi' bila perlu mengubahnya.")

    def get_editable(item_id: int) -> ItemState:
        st = get_state(item_id)
        if st.status == "belum_diproses":
            raise HTTPException(400, "Foto belum diproses")
        if st.status == "pasangan_bermasalah":
            raise HTTPException(400, "Pasangan file bermasalah")
        reject_exported(st)
        return st

    def find_ann(st: ItemState, aid: str) -> Annotation:
        a = next((a for a in st.annotations if a.aid == aid), None)
        if a is None:
            raise HTTPException(404, "Anotasi tidak ditemukan")
        return a

    def prepare_segmentation(st: ItemState) -> None:
        if not st.photo or not Path(st.photo).is_file():
            raise HTTPException(400, "File foto tidak ada")
        segmenter().set_image(Path(st.photo))

    def finish(st: ItemState) -> dict:
        if st.status not in ("selesai", "sudah_diekspor", "pasangan_bermasalah"):
            st.status = compute_status(st)
        store.save(st)
        return view(st)

    def view(st: ItemState) -> dict:
        d = asdict(st)
        d["classes"] = list(classes)
        d["n_pins"] = n_pins(st)
        d["n_no_polygon"] = n_no_polygon(st)
        return d

    def code_for(class_name: str) -> str:
        for c in classes:
            if c["class_name"] == class_name:
                return c["code"]
        raise HTTPException(400, f"Kelas tidak dikenal: {class_name}")

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/api/broken")
    def broken_items():
        return store.broken()

    @app.get("/api/items")
    def list_items():
        out = []
        for st in sorted(store.all(), key=lambda s: s.item_id):
            out.append({
                "item_id": st.item_id, "uid": st.meta.get("uid"), "status": st.status,
                "flags": st.flags, "n_annotations": len(st.annotations),
                "n_flagged": sum(1 for a in st.annotations if a.flags),
                "tray_group_id": st.meta.get("tray_group_id"),
                "step_in_tray": st.meta.get("step_in_tray"),
                "split": st.meta.get("rekomendasi_split"),
                "inliers": (st.align or {}).get("n_inliers"),
                "n_pins": n_pins(st), "n_no_polygon": n_no_polygon(st),
            })
        return out

    @app.get("/api/items/{item_id}")
    def get_item(item_id: int):
        return view(get_state(item_id))

    def _file(item_id: int, attr: str):
        path = getattr(get_state(item_id), attr)
        if not path or not Path(path).is_file():
            raise HTTPException(404, "File tidak ada")
        return FileResponse(path)

    @app.get("/api/items/{item_id}/photo")
    def get_photo(item_id: int):
        return _file(item_id, "photo")

    @app.get("/api/items/{item_id}/ref")
    def get_ref(item_id: int):
        return _file(item_id, "ref")

    @app.get("/api/items/{item_id}/pins")
    def get_pins(item_id: int):
        st = get_state(item_id)
        if not st.json or not Path(st.json).is_file():
            raise HTTPException(404, "File JSON tidak ada")
        try:
            pins = load_pinfile(Path(st.json)).pins
        except (PinFileError, OSError):
            raise HTTPException(404, "File JSON tidak terbaca")
        return [{"index": p.index, "class_name": p.class_name, "code": p.code,
                 "x": p.x, "y": p.y} for p in pins]

    @app.get("/api/files")
    def list_files():
        def names(folder: str) -> list[str]:
            d = dataset_root / folder
            return sorted(f.name for f in d.iterdir() if f.is_file()) if d.is_dir() else []
        return {"photos": names(config.PHOTO_DIR), "refs": names(config.REF_DIR),
                "jsons": names(config.JSON_DIR)}

    @app.post("/api/items/{item_id}/annotations/{aid}/point")
    def move_point(item_id: int, aid: str, body: Point):
        with lock:
            guard_batch()
            st = get_editable(item_id)
            a = find_ann(st, aid)
            a.point = [body.x, body.y]
            a.pos_extra, a.neg_extra = [], []
            prepare_segmentation(st)
            resegment(st, aid, segmenter())
            return finish(st)

    @app.post("/api/items/{item_id}/annotations/{aid}/refine")
    def refine(item_id: int, aid: str, body: Refine):
        with lock:
            guard_batch()
            st = get_editable(item_id)
            a = find_ann(st, aid)
            a.pos_extra += [list(p) for p in body.pos]
            a.neg_extra += [list(p) for p in body.neg]
            prepare_segmentation(st)
            resegment(st, aid, segmenter())
            return finish(st)

    @app.patch("/api/items/{item_id}/annotations/{aid}")
    def patch_ann(item_id: int, aid: str, body: Patch):
        if (body.class_name is None) == (body.polygon is None):
            raise HTTPException(400, "Isi salah satu: class_name atau polygon")
        with lock:
            guard_batch()
            st = get_editable(item_id)
            a = find_ann(st, aid)
            if body.class_name is not None:
                a.code = code_for(body.class_name)
                a.class_name = body.class_name
            else:
                if len(body.polygon) < 6 or len(body.polygon) % 2:
                    raise HTTPException(400, "Polygon minimal 3 titik (x,y berpasangan)")
                a.polygon = list(body.polygon)
                _recompute_flags(st)
            return finish(st)

    @app.delete("/api/items/{item_id}/annotations/{aid}")
    def delete_ann(item_id: int, aid: str):
        with lock:
            guard_batch()
            st = get_editable(item_id)
            find_ann(st, aid)
            st.annotations = [a for a in st.annotations if a.aid != aid]
            _recompute_flags(st)
            return finish(st)

    @app.post("/api/items/{item_id}/annotations")
    def add_ann(item_id: int, body: NewAnn):
        code = code_for(body.class_name)
        with lock:
            guard_batch()
            st = get_editable(item_id)
            nums = [int(a.aid[1:]) for a in st.annotations
                    if a.aid.startswith("m") and a.aid[1:].isdigit()]
            aid = f"m{1 + max(nums, default=0)}"
            st.annotations.append(Annotation(aid, body.class_name, code, [body.x, body.y],
                                             source="manual"))
            prepare_segmentation(st)
            resegment(st, aid, segmenter())
            return finish(st)

    @app.post("/api/items/{item_id}/align/manual")
    def align_manual(item_id: int, body: Pairs):
        if any(len(p) != 4 for p in body.pairs):
            raise HTTPException(400, "Tiap pasangan harus [rx, ry, px, py]")
        res = homography_from_pairs([tuple(p) for p in body.pairs])
        if not res.ok:
            raise HTTPException(400, res.reason or "Penyelarasan manual gagal")
        with lock:
            guard_batch()
            st = get_state(item_id)
            if st.status == "pasangan_bermasalah":
                raise HTTPException(400, "Pasangan file bermasalah, perbaiki pasangan dulu")
            reject_exported(st)
            process_item(st, segmenter(), align_result=res, force=True)
            store.save(st)
            return view(st)

    @app.post("/api/items/{item_id}/pair")
    def pair(item_id: int, body: PairBody):
        raw = {"photo": (body.photo, config.PHOTO_DIR), "ref": (body.ref, config.REF_DIR),
               "json": (body.json_, config.JSON_DIR)}
        chosen: dict[str, Path | None] = {}
        with lock:
            guard_batch()
            st = get_state(item_id)
            reject_exported(st)
            old = {"photo": st.photo, "ref": st.ref, "json": st.json}
            for key, (name, folder) in raw.items():
                if name is None:
                    chosen[key] = Path(old[key]) if old[key] else None
                    continue
                if not _safe_name(name):
                    raise HTTPException(400, f"Nama file tidak valid: {name}")
                base = dataset_root / folder
                p = base / name
                try:
                    inside = p.resolve().parent == base.resolve()
                except OSError:
                    inside = False
                if not inside:
                    raise HTTPException(400, f"Nama file tidak valid: {name}")
                if not p.is_file():
                    raise HTTPException(400, f"File tidak ada: {name}")
                chosen[key] = p
            # Pilihan eksplisit pengguna: UID berbeda menjadi `uid_diabaikan` (tidak memblokir);
            # JSON rusak menjadi `json_rusak` (memblokir).
            t = check_triplet(Triplet(item_id, chosen["photo"], chosen["ref"], chosen["json"]),
                              manual=True)
            new = init_state(t)
            store.save(new)
            return view(new)

    @app.post("/api/items/{item_id}/status")
    def set_status(item_id: int, body: StatusBody):
        if body.status not in ("selesai", "belum_dicek"):
            raise HTTPException(400, "Status hanya boleh 'selesai' atau 'belum_dicek'")
        with lock:
            guard_batch()
            st = get_state(item_id)
            if st.status == "sudah_diekspor":
                if body.status != "selesai":
                    reject_exported(st)
                st.status = "selesai"  # "Buka untuk diedit lagi"; meta_export disimpan sebagai riwayat
                store.save(st)
                return view(st)
            if st.status in ("pasangan_bermasalah", "belum_diproses"):
                raise HTTPException(400, "Foto belum bisa ditandai: belum diproses atau pasangan bermasalah")
            st.status = "selesai" if body.status == "selesai" else compute_status(st)
            store.save(st)
            return view(st)

    def run_batch(ids: list[int], force: bool) -> None:
        try:
            for item_id in ids:
                progress["current"] = item_id
                try:
                    with lock:
                        st = store.load(item_id)
                        if st is not None and needs_processing(st, force):
                            process_item(st, segmenter(), force=force)
                            store.save(st)
                except Exception as e:  # satu foto gagal tidak boleh menghentikan batch
                    progress["errors"].append({"item_id": item_id, "message": str(e) or repr(e)})
                progress["done"] += 1
        finally:
            progress["current"] = None
            progress["running"] = False

    @app.post("/api/process")
    def start_process(body: ProcessBody | None = None):
        body = body or ProcessBody()
        with start_lock:
            if progress["running"]:
                return {"started": False}
            guard_batch()
            progress["running"] = True
        try:
            with lock:
                rescan()
                wanted = set(body.ids) if body.ids is not None else None
                ids = []
                for st in sorted(store.all(), key=lambda s: s.item_id):
                    if wanted is not None and st.item_id not in wanted:
                        continue
                    if needs_processing(st, body.force):
                        ids.append(st.item_id)
                progress.update(running=True, done=0, total=len(ids), current=None, errors=[])
            threading.Thread(target=run_batch, args=(ids, body.force), daemon=True).start()
        except BaseException:
            progress["running"] = False
            raise
        return {"started": True}

    @app.post("/api/rescan")
    def post_rescan():
        # Selama batch berjalan, status bisa sedang ditulis batch: jangan dibuat ulang.
        if progress["running"] or locks.active_pid(batch_lock, pid_alive) is not None:
            return {"rescanned": False, "n_new": 0, "n_updated": 0, "n_removed": 0}
        return {"rescanned": True, **rescan()}

    @app.get("/api/process")
    def get_process():
        return dict(progress, errors=list(progress["errors"]))

    @app.post("/api/export")
    def do_export(body: ExportBody):
        stats: dict = {}
        baru = body.resolved_mode() == "baru"
        n_marked = 0
        failed: list[dict] = []
        with lock:
            if baru:
                guard_batch()
            out = export_coco(store, export_root or config.EXPORT_DIR,
                              statuses=("selesai",) if baru else ("selesai", "sudah_diekspor"),
                              stats=stats)
            if baru:
                at = datetime.now().astimezone().isoformat(timespec="seconds")
                for item_id in stats.get("exported_ids", []):
                    try:
                        st = store.load(item_id)
                        if st is None or st.status != "selesai":
                            continue
                        st.status = "sudah_diekspor"
                        st.meta_export = {"at": at, "folder": stats["folder"]}
                        store.save(st)
                        n_marked += 1
                    except Exception as e:  # satu foto gagal tidak boleh membatalkan hasil ekspor
                        failed.append({"item_id": item_id, "message": str(e) or repr(e)})
                if failed:
                    lines = ["", "Gagal ditandai Sudah diekspor (tandai manual / ekspor ulang):"]
                    lines += [f"  - Foto {f['item_id']}: {f['message']}" for f in failed]
                    with open(Path(out) / "export_report.txt", "a", encoding="utf-8") as fh:
                        fh.write(chr(10).join(lines) + chr(10))
        n_img = n_ann = 0
        for f in Path(out).glob("*/_annotations.coco.json"):
            d = json.loads(f.read_text(encoding="utf-8"))
            n_img += len(d.get("images", []))
            n_ann += len(d.get("annotations", []))
        return {"path": str(out), "n_images": n_img, "n_annotations": n_ann,
                "n_skipped_annotations": stats.get("n_skipped_annotations", 0),
                "n_missing_photos": stats.get("n_missing_photos", 0),
                "n_broken": stats.get("n_broken", 0), "n_marked": n_marked,
                "mark_failed": failed}

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app


def parse_args(argv=None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(prog="python -m alat_anotasi.server")
    ap.add_argument("--dataset", type=Path, default=config.DATASET_ROOT)
    ap.add_argument("--workspace", type=Path, default=config.WORKSPACE)
    ap.add_argument("--export-dir", type=Path, default=config.EXPORT_DIR)
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    return ap.parse_args(argv)


def main(argv=None) -> int:
    import webbrowser

    import uvicorn

    safe_console()
    args = parse_args(argv)
    from .segment import SamSegmenter
    # Kunci server: batch terminal menolak berjalan selama server ini hidup.
    server_lock = Path(args.workspace) / locks.SERVER_LOCK
    holder = locks.active_pid(server_lock, locks.pid_alive)
    if holder is not None and holder != os.getpid():
        print(f"Server sudah berjalan di PID {holder}; buka http://127.0.0.1:{args.port}", flush=True)
        return 2
    locks.acquire(server_lock)
    try:
        app = create_app(Store(args.workspace), args.dataset, SamSegmenter,
                         export_dir=args.export_dir)
        url = f"http://127.0.0.1:{args.port}"
        if not args.no_browser:
            threading.Timer(1.5, webbrowser.open, args=(url,)).start()
        print(f"Alat Anotasi berjalan di {url} (Ctrl+C untuk berhenti)", flush=True)
        uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")
    finally:
        locks.release(server_lock)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
