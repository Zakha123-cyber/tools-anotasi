"""Penyelarasan bingkai gambar referensi (ref) ke foto dataset."""
from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from .config import MIN_INLIERS, SCALE_RANGE
from .pinfile import Pin

PIN_MASK_RADIUS = 16
LEGEND_FRAC = 0.07
LABEL_X = (0.4, 0.6)
LABEL_Y_FRAC = 0.045
RATIO = 0.75
RANSAC_THRESH = 4.0


@dataclass
class AlignResult:
    H: list[list[float]] | None
    n_good: int
    n_inliers: int
    ok: bool
    reason: str
    method: str  # "auto" | "manual"


def is_plausible(H) -> tuple[bool, str]:
    M = np.asarray(H, float)
    if M.shape != (3, 3) or not np.all(np.isfinite(M)):
        return False, "homografi tidak valid"
    A = M[:2, :2]
    if np.linalg.det(A) <= 0:
        return False, "homografi membalik/mencerminkan gambar"
    lo, hi = SCALE_RANGE
    for i, nama in enumerate(("x", "y")):
        s = float(np.linalg.norm(A[:, i]))
        if not lo <= s <= hi:
            return False, f"skala sumbu {nama} di luar rentang ({s:.2f})"
    return True, ""


def map_points(H, pts: list[tuple[float, float]]) -> list[tuple[float, float]]:
    if not pts:
        return []
    arr = np.asarray(pts, np.float64).reshape(-1, 1, 2)
    out = cv2.perspectiveTransform(arr, np.asarray(H, np.float64)).reshape(-1, 2)
    return [(float(x), float(y)) for x, y in out]


def homography_from_pairs(pairs: list[tuple[float, float, float, float]]) -> AlignResult:
    if len(pairs) < 4:
        return AlignResult(None, len(pairs), 0, False, "minimal 4 pasang titik", "manual")
    a = np.array([(p[0], p[1]) for p in pairs], np.float64)
    b = np.array([(p[2], p[3]) for p in pairs], np.float64)
    H, mask = cv2.findHomography(a, b, 0)
    if H is None:
        return AlignResult(None, len(pairs), 0, False, "homografi tidak dapat dihitung", "manual")
    ok, reason = is_plausible(H)
    return AlignResult(H.tolist(), len(pairs), len(pairs), ok, reason, "manual")


def _read_gray(path: Path):
    data = np.fromfile(str(path), np.uint8)
    if data.size == 0:
        return None
    return cv2.imdecode(data, cv2.IMREAD_GRAYSCALE)


def _fail(reason: str, n_good: int = 0, n_inl: int = 0) -> AlignResult:
    return AlignResult(None, n_good, n_inl, False, reason, "auto")


def align_images(ref_path: Path, photo_path: Path, pins: list[Pin]) -> AlignResult:
    try:
        ref = _read_gray(Path(ref_path))
        photo = _read_gray(Path(photo_path))
    except OSError as e:
        return _fail(f"gagal membaca gambar: {e}")
    if ref is None or photo is None:
        return _fail("gambar tidak dapat dibaca")

    clahe = cv2.createCLAHE(3.0, (8, 8))
    ref, photo = clahe.apply(ref), clahe.apply(photo)

    h, w = ref.shape
    mask = np.full((h, w), 255, np.uint8)
    mask[int(round(h * (1 - LEGEND_FRAC))):, :] = 0
    mask[: int(h * LABEL_Y_FRAC), int(LABEL_X[0] * w): int(LABEL_X[1] * w)] = 0
    for p in pins:
        cv2.circle(mask, (int(round(p.x)), int(round(p.y))), PIN_MASK_RADIUS, 0, -1)

    sift = cv2.SIFT_create(8000)
    k1, d1 = sift.detectAndCompute(ref, mask)
    k2, d2 = sift.detectAndCompute(photo, None)
    if d1 is None or d2 is None or len(k1) < 4 or len(k2) < 4:
        return _fail("fitur gambar terlalu sedikit")

    # Pohon kd FLANN dan RANSAC memakai RNG OpenCV (per thread): benih tetap supaya hasil
    # penyelarasan sama dari satu proses ke proses berikutnya.
    cv2.setRNGSeed(0)
    flann = cv2.FlannBasedMatcher(dict(algorithm=1, trees=5), dict(checks=64))
    good = []
    for pair in flann.knnMatch(d1, d2, k=2):
        if len(pair) == 2 and pair[0].distance < RATIO * pair[1].distance:
            good.append(pair[0])
    if len(good) < 4:
        return _fail("kecocokan fitur terlalu sedikit", len(good))

    src = np.float32([k1[m.queryIdx].pt for m in good]).reshape(-1, 1, 2)
    dst = np.float32([k2[m.trainIdx].pt for m in good]).reshape(-1, 1, 2)
    H, inl = cv2.findHomography(src, dst, cv2.RANSAC, RANSAC_THRESH)
    if H is None:
        return _fail("homografi tidak ditemukan", len(good))
    n_inl = int(inl.sum())
    plausible, why = is_plausible(H)
    ok = n_inl >= MIN_INLIERS and plausible
    if ok:
        reason = ""
    elif n_inl < MIN_INLIERS:
        reason = f"inlier terlalu sedikit ({n_inl} < {MIN_INLIERS})"
    else:
        reason = why
    return AlignResult(H.tolist(), len(good), n_inl, ok, reason, "auto")
