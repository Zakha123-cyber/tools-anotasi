"""Benchmark SAM: selaraskan ref ke foto, segmentasi semua pin, hitung waktu dan flag."""
import argparse
import sys
import time
from collections import Counter
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from alat_anotasi import config
from alat_anotasi.align import align_images, map_points
from alat_anotasi.pinfile import load_pinfile
from alat_anotasi.segment import SamSegmenter, flag_annotations, mask_to_polygon


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--photo", type=Path, required=True)
    ap.add_argument("--json", type=Path, required=True)
    ap.add_argument("--ref", type=Path, required=True)
    ap.add_argument("--model", default=config.SAM_MODEL)
    a = ap.parse_args()

    pf = load_pinfile(a.json)
    res = align_images(a.ref, a.photo, pf.pins)
    if not res.ok:
        sys.exit(f"penyelarasan gagal: {res.reason}")
    pts = map_points(res.H, [(p.x, p.y) for p in pf.pins])

    seg = SamSegmenter(a.model)
    t0 = time.perf_counter()
    seg.set_image(a.photo)
    t_set = time.perf_counter() - t0

    polys, times = {}, []
    for i, pt in enumerate(pts):
        t = time.perf_counter()
        m = seg.segment([pt], [])
        polys[str(i)] = mask_to_polygon(m, pt)
        times.append((time.perf_counter() - t) * 1000)
    flags = flag_annotations(polys)
    cnt = Counter(f for fl in flags.values() for f in fl)
    n_flagged = sum(1 for fl in flags.values() if fl)

    print(f"model={a.model} foto={a.photo.name} pin={len(pts)}")
    print(f"set_image: {t_set:.2f} s")
    print(f"segment rata-rata: {np.mean(times):.0f} ms/titik")
    print(f"flag: {dict(cnt)} (anotasi berflag: {n_flagged}/{len(pts)})")

    img = cv2.imdecode(np.fromfile(str(a.photo), np.uint8), cv2.IMREAD_COLOR)
    for i, (k, poly) in enumerate(polys.items()):
        bad = bool(flags[k])
        color = (0, 0, 255) if bad else (0, 255, 0)
        if poly:
            cv2.polylines(img, [np.round(np.array(poly).reshape(-1, 2)).astype(np.int32)], True, color, 1)
        cv2.circle(img, (int(pts[i][0]), int(pts[i][1])), 2, (255, 0, 0), -1)
    out = config.WORKSPACE / "bench"
    out.mkdir(parents=True, exist_ok=True)
    name = f"{Path(a.model).stem}_{a.photo.stem}.png"
    cv2.imwrite(str(out / name), img)
    print(f"overlay: {out / name}")


if __name__ == "__main__":
    main()
