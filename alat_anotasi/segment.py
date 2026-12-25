"""Segmentasi titik -> polygon dengan SAM, plus flag kualitas."""
from __future__ import annotations

import statistics
from pathlib import Path
from typing import Protocol

import cv2
import numpy as np

from . import config

NEAR_PX = 10
APPROX_EPS = 0.01
SMALL_RATIO = 0.25
LARGE_RATIO = 4.0
MIN_POLYS_FOR_SIZE = 3
OVERLAP_IOU = 0.3
# `titik_di_latar`: rata-rata patch lingkaran radius BG_RADIUS di sekitar titik terang (V HSV)
# dan pucat (S HSV). V dikalibrasi pada foto TRAY-003 (lihat README): 0.85 menandai satu pin
# yang polygonnya benar (V 219), jadi dinaikkan ke 0.88.
BG_RADIUS = 4
BG_V_FRAC = 0.88
BG_S_FRAC = 0.12


class Segmenter(Protocol):
    def set_image(self, path: Path) -> None: ...

    def segment(self, pos: list[tuple[float, float]], neg: list[tuple[float, float]]) -> np.ndarray: ...


def _read_bgr(path: Path) -> np.ndarray:
    img = cv2.imdecode(np.fromfile(str(path), np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError(f"gambar tidak dapat dibaca: {path}")
    return img


class SamSegmenter:
    def __init__(self, model: str = config.SAM_MODEL):
        from ultralytics.models.sam import Predictor, SAM2Predictor

        p = Path(model)
        if not p.is_absolute() and p.parent == Path("."):
            config.MODELS_DIR.mkdir(parents=True, exist_ok=True)
            p = config.MODELS_DIR / model
        cls = SAM2Predictor if "sam2" in p.name.lower() else Predictor
        overrides = dict(conf=0.25, task="segment", mode="predict", imgsz=1024,
                         model=str(p), save=False, verbose=False)
        self._predictor = cls(overrides=overrides)
        self._path: Path | None = None
        self._shape: tuple[int, int] | None = None

    def set_image(self, path: Path) -> None:
        path = Path(path)
        if self._path == path:
            return
        img = _read_bgr(path)
        self._predictor.set_image(img)
        self._path = path
        self._shape = img.shape[:2]

    def segment(self, pos, neg) -> np.ndarray:
        if self._shape is None:
            raise RuntimeError("set_image belum dipanggil")
        h, w = self._shape
        pts = [[float(x), float(y)] for x, y in pos] + [[float(x), float(y)] for x, y in neg]
        labels = [1] * len(pos) + [0] * len(neg)
        # nested -> satu prompt (1, N, 2): semua klik membentuk SATU objek
        results = self._predictor(points=[pts], labels=[labels])
        masks = results[0].masks if results else None
        if masks is None or len(masks.data) == 0:
            return np.zeros((h, w), bool)
        m = masks.data[0].cpu().numpy() > 0.5
        if m.shape != (h, w):
            m = cv2.resize(m.astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST).astype(bool)
        return m


def mask_to_polygon(mask: np.ndarray, point: tuple[float, float]) -> list[float] | None:
    m = np.asarray(mask).astype(np.uint8)
    if not m.any():
        return None
    n, labels = cv2.connectedComponents(m, connectivity=8)
    px, py = point
    xi, yi = int(round(px)), int(round(py))
    h, w = m.shape
    lab = 0
    if 0 <= xi < w and 0 <= yi < h:
        lab = int(labels[yi, xi])
    if lab == 0:
        ys, xs = np.nonzero(m)
        d = np.hypot(xs - px, ys - py)
        i = int(np.argmin(d))
        if d[i] > NEAR_PX:
            return None
        lab = int(labels[ys[i], xs[i]])
    comp = (labels == lab).astype(np.uint8)
    contours, _ = cv2.findContours(comp, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not contours:
        return None
    cnt = max(contours, key=cv2.contourArea)
    approx = cv2.approxPolyDP(cnt, APPROX_EPS * cv2.arcLength(cnt, True), True).reshape(-1, 2)
    if len(approx) < 3:
        approx = cnt.reshape(-1, 2)
        if len(approx) < 3:
            return None
    return [float(v) for xy in approx for v in xy]


def _xy(poly: list[float]) -> np.ndarray:
    return np.asarray(poly, np.float64).reshape(-1, 2)


def polygon_area(poly: list[float]) -> float:
    p = _xy(poly)
    x, y = p[:, 0], p[:, 1]
    return float(abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))) / 2)


def polygon_bbox(poly: list[float]) -> list[float]:
    p = _xy(poly)
    x0, y0 = p.min(axis=0)
    x1, y1 = p.max(axis=0)
    return [float(x0), float(y0), float(x1 - x0), float(y1 - y0)]


def _raster(poly: list[float], x0: int, y0: int, w: int, h: int) -> np.ndarray:
    m = np.zeros((h, w), np.uint8)
    pts = np.round(_xy(poly) - [x0, y0]).astype(np.int32)
    cv2.fillPoly(m, [pts], 1)
    return m.astype(bool)


def _iou(a: list[float], b: list[float]) -> float:
    ba, bb = polygon_bbox(a), polygon_bbox(b)
    if ba[0] > bb[0] + bb[2] or bb[0] > ba[0] + ba[2] or ba[1] > bb[1] + bb[3] or bb[1] > ba[1] + ba[3]:
        return 0.0
    x0 = int(np.floor(min(ba[0], bb[0])))
    y0 = int(np.floor(min(ba[1], bb[1])))
    x1 = int(np.ceil(max(ba[0] + ba[2], bb[0] + bb[2]))) + 1
    y1 = int(np.ceil(max(ba[1] + ba[3], bb[1] + bb[3]))) + 1
    ma = _raster(a, x0, y0, x1 - x0, y1 - y0)
    mb = _raster(b, x0, y0, x1 - x0, y1 - y0)
    union = np.logical_or(ma, mb).sum()
    return float(np.logical_and(ma, mb).sum() / union) if union else 0.0


def on_background(hsv: np.ndarray, point: tuple[float, float]) -> bool:
    """True bila patch di sekitar titik terlihat seperti latar putih (terang dan tidak berwarna)."""
    h, w = hsv.shape[:2]
    x, y = int(round(point[0])), int(round(point[1]))
    r = BG_RADIUS
    x0, y0, x1, y1 = max(0, x - r), max(0, y - r), min(w, x + r + 1), min(h, y + r + 1)
    if x0 >= x1 or y0 >= y1:
        return False
    yy, xx = np.mgrid[y0:y1, x0:x1]
    disk = (xx - x) ** 2 + (yy - y) ** 2 <= r * r
    if not disk.any():
        return False
    patch = hsv[y0:y1, x0:x1][disk]
    return bool(patch[:, 2].mean() > BG_V_FRAC * 255 and patch[:, 1].mean() < BG_S_FRAC * 255)


def flag_annotations(polys: dict[str, list[float] | None]) -> dict[str, list[str]]:
    flags: dict[str, list[str]] = {k: [] for k in polys}
    valid = {k: p for k, p in polys.items() if p is not None}
    for k, p in polys.items():
        if p is None:
            flags[k].append("mask_kosong")
    if len(valid) >= MIN_POLYS_FOR_SIZE:
        areas = {k: polygon_area(p) for k, p in valid.items()}
        med = statistics.median(areas.values())
        for k, a in areas.items():
            if a < SMALL_RATIO * med:
                flags[k].append("mask_terlalu_kecil")
            elif a > LARGE_RATIO * med:
                flags[k].append("mask_terlalu_besar")
    keys = list(valid)
    boxes = {k: polygon_bbox(valid[k]) for k in keys}
    order = sorted(keys, key=lambda k: boxes[k][0])
    for i, ka in enumerate(order):
        ra = boxes[ka][0] + boxes[ka][2]
        for kb in order[i + 1:]:
            if boxes[kb][0] > ra:
                break
            if _iou(valid[ka], valid[kb]) > OVERLAP_IOU:
                for k in (ka, kb):
                    if "tumpang_tindih" not in flags[k]:
                        flags[k].append("tumpang_tindih")
    return flags
