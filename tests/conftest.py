from pathlib import Path

REAL_DATASET = Path(r"D:\SKRIPSI\DATASET")

import cv2
import numpy as np


class FakeSegmenter:
    """Segmenter palsu: mask lingkaran radius 20 px di titik positif pertama."""

    def __init__(self, shape=(1728, 1728)):
        self.shape = shape
        self.path = None

    def set_image(self, path):
        self.path = path

    def segment(self, pos, neg):
        mask = np.zeros(self.shape, np.uint8)
        if pos:
            cv2.circle(mask, (int(round(pos[0][0])), int(round(pos[0][1]))), 20, 1, -1)
        return mask.astype(bool)


import json

import pytest

# Latar sintetis abu-abu (V=200): di bawah ambang `titik_di_latar`, jadi tidak memicu flag itu.
BG = 200

H_TRUE = np.array([[1.33, 0.02, -8.0], [-0.01, 1.48, 12.0], [0, 0, 1]], float)


def make_ref(seed=1, size=1408):
    rng = np.random.default_rng(seed)
    img = np.full((size, size), BG, np.uint8)
    for _ in range(1500):
        c = (int(rng.integers(0, size)), int(rng.integers(0, size)))
        ax = (int(rng.integers(6, 30)), int(rng.integers(6, 30)))
        cv2.ellipse(img, c, ax, float(rng.integers(0, 180)), 0, 360,
                    int(rng.integers(30, 200)), -1)
    noise = rng.normal(0, 6, img.shape)
    return np.clip(img + noise, 0, 255).astype(np.uint8)


INSIDE_PINS = [(300, 300), (600, 700), (900, 500)]
EDGE_PIN = (1300, 1300)  # H_TRUE memetakan ke y sekitar 1936, di luar foto 1728


def build_triplet(root, pins, blank_ref=False, item_id=4):
    from alat_anotasi import config
    from alat_anotasi.pairing import scan_dataset

    for d in (config.PHOTO_DIR, config.REF_DIR, config.JSON_DIR):
        (root / d).mkdir(parents=True, exist_ok=True)
    ref = make_ref()
    photo = cv2.warpPerspective(ref, H_TRUE, (1728, 1728), borderValue=BG)
    if blank_ref:
        ref = np.full_like(ref, BG)
    n = f"{item_id:04d}"
    cv2.imwrite(str(root / config.PHOTO_DIR / f"SCN_{n[1:]}.jpg"), photo)
    cv2.imwrite(str(root / config.REF_DIR / f"SCN-{n}_ref.png"), ref)
    data = {
        "uid": f"SCN-{n}",
        "resolution": {"width": 1408, "height": 1408},
        "pinpoints": [
            {"index": i + 1, "class_name": "Biji", "code": "B", "x_px": x, "y_px": y}
            for i, (x, y) in enumerate(pins)
        ],
    }
    (root / config.JSON_DIR / f"SCN-{n}_coords.json").write_text(json.dumps(data), encoding="utf-8")
    return next(t for t in scan_dataset(root) if t.item_id == item_id)


@pytest.fixture(autouse=True)
def _isolate_real_dirs(tmp_path, monkeypatch):
    """Tidak ada tes yang boleh menyentuh workspace/ atau export/ yang asli."""
    from alat_anotasi import config
    monkeypatch.setattr(config, "EXPORT_DIR", tmp_path / "_cfg_export")
    monkeypatch.setattr(config, "WORKSPACE", tmp_path / "_cfg_workspace")


@pytest.fixture
def synthetic_triplet(tmp_path):
    return build_triplet(tmp_path, INSIDE_PINS)


@pytest.fixture
def synthetic_triplet_with_edge_pin(tmp_path):
    return build_triplet(tmp_path, INSIDE_PINS + [EDGE_PIN])


@pytest.fixture
def triplet_with_blank_ref(tmp_path):
    return build_triplet(tmp_path, INSIDE_PINS, blank_ref=True)
