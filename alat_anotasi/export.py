import json
import shutil
from datetime import datetime
from pathlib import Path
from typing import Sequence

from .segment import polygon_area, polygon_bbox
from .store import Store

SPLITS = ("train", "valid", "test")
_SPLIT_MAP = {"train": "train", "valid": "valid", "validation": "valid", "val": "valid",
              "test": "test"}


def _new_dir(out_root: Path) -> Path:
    base = out_root / datetime.now().strftime("%Y%m%d-%H%M%S")
    path, n = base, 1
    while path.exists():
        n += 1
        path = base.with_name(f"{base.name}-{n}")
    path.mkdir(parents=True)
    return path


def export_coco(store: Store, out_root: Path, statuses: Sequence[str] = ("selesai",),
                stats: dict | None = None) -> Path:
    """Ekspor COCO per split; hanya foto dengan status di `statuses`. Bila `stats` diberikan, diisi
    jumlah anotasi tanpa polygon yang dilewati (`n_skipped_annotations`), foto yang filenya hilang
    (`n_missing_photos`), `exported_ids` (foto yang benar-benar tertulis) dan `folder` (nama folder ekspor)."""
    out = _new_dir(Path(out_root))
    notes_unknown: list[str] = []
    notes_skipped: list[str] = []
    notes_missing: list[str] = []
    notes_dup: list[str] = []
    notes_broken = [f"{b['file']}: {b['error']}" for b in store.broken()]
    per_split: dict[str, list] = {s: [] for s in SPLITS}

    for st in sorted(store.all(), key=lambda s: s.item_id):
        if st.status not in statuses:
            continue
        raw = str(st.meta.get("rekomendasi_split") or "")
        split = _SPLIT_MAP.get(raw.strip().lower())
        if split is None:
            split = "train"
            notes_unknown.append(
                f"Foto {st.item_id}: split '{raw}' tidak dikenal, dimasukkan ke train")
        src = Path(st.photo) if st.photo else None
        if src is None or not src.is_file():
            notes_missing.append(f"Foto {st.item_id}: file foto tidak ada ({st.photo}), dilewati")
            continue
        per_split[split].append((st, src))

    names = set()
    for items in per_split.values():
        for st, _ in items:
            names.update(a.class_name for a in st.annotations if a.polygon)
    categories = [{"id": i, "name": n, "supercategory": "none"}
                  for i, n in enumerate(sorted(names), 1)]
    cat_id = {c["name"]: c["id"] for c in categories}

    counts: dict[str, tuple[int, int]] = {}
    exported_ids: list[int] = []
    for split, items in per_split.items():
        if not items:
            continue
        sdir = out / split
        sdir.mkdir()
        images, annotations = [], []
        seen_src: set[Path] = set()
        used_names: set[str] = set()
        for st, src in items:
            resolved = src.resolve()
            if resolved in seen_src:
                notes_dup.append(f"Foto {st.item_id}: file {src.name} sudah diekspor "
                                 f"di split {split} oleh foto lain, dilewati")
                continue
            seen_src.add(resolved)
            fname, n = src.name, 1
            while fname.lower() in used_names:
                n += 1
                fname = f"{src.stem}_{n}{src.suffix}"
            if fname != src.name:
                notes_dup.append(f"Foto {st.item_id}: nama {src.name} sudah dipakai "
                                 f"di split {split}, disalin sebagai {fname}")
            used_names.add(fname.lower())
            shutil.copy2(src, sdir / fname)
            exported_ids.append(st.item_id)
            w, h = st.photo_size or [0, 0]
            image_id = len(images) + 1
            images.append({"id": image_id, "file_name": fname, "width": w, "height": h})
            for a in st.annotations:
                if not a.polygon:
                    notes_skipped.append(
                        f"Foto {st.item_id}, anotasi {a.aid}: tidak ada polygon, dilewati")
                    continue
                annotations.append({
                    "id": len(annotations) + 1, "image_id": image_id,
                    "category_id": cat_id[a.class_name], "segmentation": [list(a.polygon)],
                    "bbox": polygon_bbox(a.polygon), "area": polygon_area(a.polygon),
                    "iscrowd": 0,
                })
        coco = {
            "info": {"description": "Ekspor alat_anotasi", "version": "1.0",
                     "date_created": datetime.now().isoformat(timespec="seconds")},
            "licenses": [{"id": 1, "name": "Unknown", "url": ""}],
            "categories": categories, "images": images, "annotations": annotations,
        }
        (sdir / "_annotations.coco.json").write_text(
            json.dumps(coco, ensure_ascii=False), encoding="utf-8")
        counts[split] = (len(images), len(annotations))

    lines = ["Laporan ekspor COCO", "", "Jumlah per split:"]
    for s in SPLITS:
        ni, na = counts.get(s, (0, 0))
        lines.append(f"  {s}: {ni} gambar, {na} anotasi")
    lines.append(f"Total: {sum(c[0] for c in counts.values())} gambar, "
                 f"{sum(c[1] for c in counts.values())} anotasi")
    for title, notes in (("Peringatan split tidak dikenal", notes_unknown),
                         ("Anotasi dilewati", notes_skipped),
                         ("Foto tidak ditemukan", notes_missing),
                         ("Duplikat atau nama file bentrok", notes_dup),
                         ("File status bermasalah (tidak diekspor)", notes_broken)):
        if notes:
            lines += ["", f"{title}:"] + [f"  - {n}" for n in notes]
    (out / "export_report.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    if stats is not None:
        stats.update(n_skipped_annotations=len(notes_skipped), n_missing_photos=len(notes_missing),
                     n_broken=len(notes_broken), exported_ids=sorted(exported_ids), folder=out.name)
    return out
