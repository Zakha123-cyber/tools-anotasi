import cv2
import numpy as np
import pytest

from alat_anotasi.align import (
    align_images, homography_from_pairs, is_plausible, map_points,
)
from alat_anotasi.pinfile import load_pinfile
from tests.conftest import REAL_DATASET

H_TRUE = np.array([[1.33, 0.02, -8.0], [-0.01, 1.48, 12.0], [0, 0, 1]], float)


def make_ref(seed=1, size=1408):
    rng = np.random.default_rng(seed)
    img = np.full((size, size), 225, np.uint8)
    for _ in range(1500):
        c = (int(rng.integers(0, size)), int(rng.integers(0, size)))
        ax = (int(rng.integers(6, 30)), int(rng.integers(6, 30)))
        cv2.ellipse(img, c, ax, float(rng.integers(0, 180)), 0, 360,
                    int(rng.integers(30, 200)), -1)
    noise = rng.normal(0, 6, img.shape)
    return np.clip(img + noise, 0, 255).astype(np.uint8)


def write(path, img):
    cv2.imwrite(str(path), img)


def grid_pts():
    return [(x, y) for x in range(200, 1200, 200) for y in range(200, 1200, 200)]


def max_point_error(H_est, H_true, pts):
    a = np.array(map_points(H_est, pts))
    b = np.array(map_points(H_true.tolist(), pts))
    return float(np.max(np.linalg.norm(a - b, axis=1)))


def test_recovers_synthetic_homography(tmp_path):
    ref = make_ref()
    photo = cv2.warpPerspective(ref, H_TRUE, (1728, 1728), borderValue=225)
    write(tmp_path / "ref.png", ref)
    write(tmp_path / "photo.jpg", photo)
    res = align_images(tmp_path / "ref.png", tmp_path / "photo.jpg", pins=[])
    assert res.ok and res.n_inliers >= 15 and res.method == "auto"
    assert max_point_error(res.H, H_TRUE, grid_pts()) < 3.0


def test_recovers_rotated_90(tmp_path):
    ref = make_ref(seed=2)
    photo = cv2.warpPerspective(ref, H_TRUE, (1728, 1728), borderValue=225)
    photo = cv2.rotate(photo, cv2.ROTATE_90_CLOCKWISE)
    write(tmp_path / "ref.png", ref)
    write(tmp_path / "photo.jpg", photo)
    assert align_images(tmp_path / "ref.png", tmp_path / "photo.jpg", pins=[]).ok


def test_unrelated_images_not_ok_no_raise(tmp_path):
    write(tmp_path / "ref.png", make_ref(seed=3))
    write(tmp_path / "photo.jpg", cv2.resize(make_ref(seed=4), (1728, 1728)))
    res = align_images(tmp_path / "ref.png", tmp_path / "photo.jpg", pins=[])
    assert not res.ok and res.reason


def test_unreadable_image_not_ok(tmp_path):
    res = align_images(tmp_path / "x.png", tmp_path / "y.jpg", pins=[])
    assert not res.ok and res.H is None


def test_implausible_flip_rejected():
    ok, reason = is_plausible([[-1, 0, 0], [0, 1, 0], [0, 0, 1]])
    assert not ok and reason


def test_homography_from_pairs_exact():
    pairs = [(0, 0, 10, 10), (100, 0, 143, 10), (0, 100, 10, 158), (100, 100, 143, 158)]
    res = homography_from_pairs(pairs)
    assert res.ok and res.method == "manual"
    assert map_points(res.H, [(50, 50)])[0] == pytest.approx((76.5, 84.0), abs=0.5)


def test_homography_from_pairs_too_few():
    res = homography_from_pairs([(0, 0, 1, 1)] * 3)
    assert not res.ok and res.reason == "minimal 4 pasang titik"


REAL = REAL_DATASET / "DATASET GAMBAR"
SUFFIX = {4: "0004", 167: "0167", 532: "0532", 612: "0612"}


def real_paths(n):
    s = SUFFIX[n]
    return (REAL_DATASET / "DATASET GAMBAR" / f"SCN_{s[1:]}.jpg",
            REAL_DATASET / "DATASET REFERENSI TITIK GAMBAR" / f"SCN-{s}_ref.png",
            REAL_DATASET / "DATASET REFERENSI TITIK JSON" / f"SCN-{s}_coords.json")


@pytest.mark.skipif(not REAL.exists(), reason="data asli tidak ada")
@pytest.mark.parametrize("n", [4, 167, 532, 612])
def test_real_items_align(n):
    photo, ref, js = real_paths(n)
    res = align_images(ref, photo, load_pinfile(js).pins)
    print(n, res.n_inliers, res.H)
    assert res.ok


@pytest.mark.skipif(not REAL.exists(), reason="data asli tidak ada")
def test_real_scn0004_hull_pin_lands_on_hull():
    photo, ref, js = real_paths(4)
    pf = load_pinfile(js)
    res = align_images(ref, photo, pf.pins)
    assert res.ok and res.n_inliers >= 25
    hl = next(p for p in pf.pins if p.code == "HL" and p.y < 200)
    x, y = map_points(res.H, [(hl.x, hl.y)])[0]
    assert abs(x - 137) < 25 and abs(y - 133) < 25
