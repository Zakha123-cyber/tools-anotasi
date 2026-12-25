import cv2
import numpy as np
import pytest

from alat_anotasi.segment import (
    SamSegmenter,
    flag_annotations,
    mask_to_polygon,
    polygon_area,
    polygon_bbox,
)
from conftest import REAL_DATASET

REAL_PHOTO = REAL_DATASET / "DATASET GAMBAR" / "SCN_004.jpg"


def two_disks(centers, r, shape):
    m = np.zeros(shape, np.uint8)
    for c in centers:
        cv2.circle(m, c, r, 1, -1)
    return m.astype(bool)


def disk_poly(r, c=(100, 100), n=24):
    t = np.linspace(0, 2 * np.pi, n, endpoint=False)
    return [v for a in t for v in (c[0] + r * np.cos(a), c[1] + r * np.sin(a))]


def test_mask_to_polygon_picks_component_under_point():
    mask = two_disks(centers=[(50, 50), (150, 50)], r=20, shape=(100, 200))
    poly = mask_to_polygon(mask, (150, 50))
    assert 129 <= polygon_bbox(poly)[0] < 135  # kontur melalui pusat piksel: tepat 130


def test_nearest_component_within_10px():
    mask = two_disks(centers=[(50, 50)], r=20, shape=(100, 200))
    assert mask_to_polygon(mask, (76, 50)) is not None
    assert mask_to_polygon(mask, (150, 50)) is None


def test_empty_mask_returns_none():
    assert mask_to_polygon(np.zeros((50, 50), bool), (10, 10)) is None


def test_area_and_bbox():
    sq = [0, 0, 10, 0, 10, 5, 0, 5]
    assert polygon_area(sq) == 50
    assert polygon_bbox(sq) == [0, 0, 10, 5]


def test_size_flags():
    polys = {
        "a": disk_poly(20, c=(100, 100)),
        "b": disk_poly(20, c=(300, 100)),
        "c": disk_poly(20, c=(500, 100)),
        "d": disk_poly(60, c=(300, 400)),
        "e": disk_poly(5, c=(600, 400)),
    }
    f = flag_annotations(polys)
    assert "mask_terlalu_besar" in f["d"] and "mask_terlalu_kecil" in f["e"] and f["a"] == []


def test_size_flags_need_three_polygons():
    f = flag_annotations({"a": disk_poly(20), "b": disk_poly(60, c=(400, 400))})
    assert f == {"a": [], "b": []}


def test_none_is_mask_kosong():
    f = flag_annotations({"a": None, "b": disk_poly(20)})
    assert f["a"] == ["mask_kosong"] and f["b"] == []


def test_overlap_flag():
    f = flag_annotations({"a": disk_poly(20, c=(100, 100)), "b": disk_poly(20, c=(105, 100))})
    assert "tumpang_tindih" in f["a"] and "tumpang_tindih" in f["b"]


def test_no_overlap_for_touching_neighbours():
    f = flag_annotations({"a": disk_poly(20, c=(100, 100)), "b": disk_poly(20, c=(140, 100))})
    assert f["a"] == [] and f["b"] == []


@pytest.mark.slow
def test_sam_on_real_photo_returns_bean_sized_mask():
    s = SamSegmenter()
    s.set_image(REAL_PHOTO)
    poly = mask_to_polygon(s.segment([(137, 133)], []), (137, 133))
    assert 600 < polygon_area(poly) < 6000


@pytest.fixture(scope="module")
def sam_on_photo():
    s = SamSegmenter()
    s.set_image(REAL_PHOTO)
    return s


@pytest.mark.slow
def test_negative_click_changes_mask(sam_on_photo):
    m1 = sam_on_photo.segment([(137, 133)], [])
    ys, xs = np.nonzero(m1)
    # titik di dalam mask pertama, jauh dari titik positif
    d = np.hypot(xs - 137, ys - 133)
    i = int(np.argmax(d))
    neg = (float(xs[i]), float(ys[i]))
    m2 = sam_on_photo.segment([(137, 133)], [neg])
    assert m2.sum() < m1.sum()
    assert not m2[int(neg[1]), int(neg[0])]


@pytest.mark.slow
def test_two_positives_make_one_mask_covering_both(sam_on_photo):
    m1 = sam_on_photo.segment([(137, 133)], [])
    ys, xs = np.nonzero(m1)
    d = np.hypot(xs - 137, ys - 133)
    i = int(np.argmin(np.abs(d - 0.5 * d.max())))
    p2 = (float(xs[i]), float(ys[i]))
    m = sam_on_photo.segment([(137, 133), p2], [])
    assert m[133, 137] and m[int(p2[1]), int(p2[0])]
    assert m.any()
