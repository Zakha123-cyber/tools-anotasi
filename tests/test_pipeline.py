from alat_anotasi.align import AlignResult
from alat_anotasi.pipeline import init_state, process_item, resegment
from alat_anotasi.segment import polygon_bbox
from tests.conftest import FakeSegmenter, H_TRUE


class CountingSegmenter(FakeSegmenter):
    def __init__(self):
        super().__init__()
        self.calls = []

    def segment(self, pos, neg):
        assert pos, "positif kosong"
        self.calls.append((list(pos), list(neg)))
        return super().segment(pos, neg)


def test_init_state(synthetic_triplet):
    s = init_state(synthetic_triplet)
    assert s.status == "belum_diproses" and s.meta["uid"] == "SCN-0004"
    assert isinstance(s.photo, str) and s.annotations == []


def test_init_state_bad_json_flags(synthetic_triplet):
    synthetic_triplet.json.write_text("bukan json", encoding="utf-8")
    s = init_state(synthetic_triplet)
    assert s.status == "pasangan_bermasalah" and s.flags == ["json_rusak"]


def test_init_state_problem_triplet(synthetic_triplet):
    synthetic_triplet.flags.append("foto_tidak_ada")
    assert init_state(synthetic_triplet).status == "pasangan_bermasalah"


def test_init_state_missing_ref_is_not_blocking(synthetic_triplet):
    synthetic_triplet.ref = None
    synthetic_triplet.flags.append("ref_tidak_ada")
    s = init_state(synthetic_triplet)
    assert s.status == "belum_diproses" and s.flags == ["ref_tidak_ada"]


def test_init_state_uid_diabaikan_is_not_blocking(synthetic_triplet):
    synthetic_triplet.flags.append("uid_diabaikan")
    assert init_state(synthetic_triplet).status == "belum_diproses"


def test_process_without_ref_then_manual_align(synthetic_triplet):
    synthetic_triplet.ref = None
    synthetic_triplet.flags.append("ref_tidak_ada")
    seg = CountingSegmenter()
    s = process_item(init_state(synthetic_triplet), seg)
    assert s.status == "perlu_perhatian"
    assert "penyelarasan_meragukan" in s.flags and "ref_tidak_ada" in s.flags
    assert s.annotations == [] and seg.calls == []
    assert s.align["ok"] is False and s.align["reason"]
    good = AlignResult(H_TRUE.tolist(), 4, 4, True, "", "manual")
    s = process_item(s, seg, align_result=good, force=True)
    assert [a.aid for a in s.annotations] == ["p1", "p2", "p3"]
    assert all(a.polygon for a in s.annotations)
    assert "penyelarasan_meragukan" not in s.flags
    # ref_tidak_ada hanya informasi: tidak membuat foto perlu_perhatian
    assert s.status == "belum_dicek"


def test_process_item_corrupt_json_flags_json_rusak(synthetic_triplet):
    s = init_state(synthetic_triplet)
    synthetic_triplet.json.write_text('{"uid": 4}', encoding="utf-8")
    s = process_item(s, FakeSegmenter())
    assert s.status == "pasangan_bermasalah" and "json_rusak" in s.flags


def test_process_item_with_fake_segmenter(synthetic_triplet):
    s = process_item(init_state(synthetic_triplet), FakeSegmenter())
    assert s.status == "belum_dicek" and len(s.annotations) == 3
    assert all(a.polygon for a in s.annotations)
    assert s.photo_size == [1728, 1728]
    assert s.align["ok"] is True and isinstance(s.align, dict)
    assert [a.aid for a in s.annotations] == ["p1", "p2", "p3"]
    assert all(a.source == "pin" for a in s.annotations)


def test_pin_outside_photo_flagged(synthetic_triplet_with_edge_pin):
    seg = CountingSegmenter()
    s = process_item(init_state(synthetic_triplet_with_edge_pin), seg)
    a = next(a for a in s.annotations if "di_luar_foto" in a.flags)
    assert a.polygon is None and s.status == "perlu_perhatian"
    assert len(seg.calls) == 3


def test_failed_alignment_marks_attention(triplet_with_blank_ref):
    s = process_item(init_state(triplet_with_blank_ref), FakeSegmenter())
    assert s.status == "perlu_perhatian" and "penyelarasan_meragukan" in s.flags


def test_manual_alignment_clears_flag(triplet_with_blank_ref):
    s = process_item(init_state(triplet_with_blank_ref), FakeSegmenter())
    good = AlignResult(H_TRUE.tolist(), 10, 10, True, "", "manual")
    s = process_item(s, FakeSegmenter(), align_result=good)
    assert "penyelarasan_meragukan" not in s.flags
    assert s.status == "belum_dicek" and s.align["method"] == "manual"


def test_selesai_not_overwritten(synthetic_triplet):
    s = init_state(synthetic_triplet)
    s.status = "selesai"
    assert process_item(s, FakeSegmenter()).status == "selesai"
    assert process_item(s, FakeSegmenter()).annotations == []
    forced = process_item(s, FakeSegmenter(), force=True)
    assert len(forced.annotations) == 3 and forced.status == "belum_dicek"


def test_pasangan_bermasalah_unchanged(synthetic_triplet):
    synthetic_triplet.flags.append("uid_tidak_cocok")
    s = init_state(synthetic_triplet)
    before = (s.status, list(s.flags), list(s.annotations))
    out = process_item(s, FakeSegmenter())
    assert (out.status, out.flags, out.annotations) == before


def test_resegment_uses_moved_point(synthetic_triplet):
    seg = FakeSegmenter()
    s = process_item(init_state(synthetic_triplet), seg)
    a = next(a for a in s.annotations if a.aid == "p1")
    old = polygon_bbox(a.polygon)
    a.point = [a.point[0] + 200, a.point[1] + 100]
    s = resegment(s, "p1", seg)
    new = polygon_bbox(next(a for a in s.annotations if a.aid == "p1").polygon)
    assert abs((new[0] - old[0]) - 200) < 3 and abs((new[1] - old[1]) - 100) < 3


def test_resegment_recomputes_di_luar_foto(synthetic_triplet_with_edge_pin):
    seg = FakeSegmenter()
    s = process_item(init_state(synthetic_triplet_with_edge_pin), seg)
    a = next(a for a in s.annotations if "di_luar_foto" in a.flags)
    a.point = [800.0, 800.0]
    s = resegment(s, a.aid, seg)
    a = next(x for x in s.annotations if x.aid == a.aid)
    assert "di_luar_foto" not in a.flags and a.polygon

    a.point = [5000.0, 5000.0]
    s = resegment(s, a.aid, seg)
    a = next(x for x in s.annotations if x.aid == a.aid)
    assert "di_luar_foto" in a.flags and a.polygon is None


def test_resegment_passes_extras(synthetic_triplet):
    seg = CountingSegmenter()
    s = process_item(init_state(synthetic_triplet), seg)
    a = s.annotations[0]
    a.pos_extra = [[a.point[0] + 5, a.point[1]]]
    a.neg_extra = [[1.0, 1.0]]
    seg.calls.clear()
    resegment(s, a.aid, seg)
    assert seg.calls == [([tuple(a.point), (a.point[0] + 5, a.point[1])], [(1.0, 1.0)])]


def _paint(path, center, bgr, r=40):
    import cv2
    import numpy as np
    img = cv2.imdecode(np.fromfile(str(path), np.uint8), cv2.IMREAD_COLOR)
    cv2.circle(img, (int(round(center[0])), int(round(center[1]))), r, bgr, -1)
    cv2.imwrite(str(path), img)


def _mapped(pt):
    v = H_TRUE @ [pt[0], pt[1], 1]
    return (v[0] / v[2], v[1] / v[2])


def test_titik_di_latar_flag(synthetic_triplet):
    from tests.conftest import INSIDE_PINS
    photo = synthetic_triplet.photo
    _paint(photo, _mapped(INSIDE_PINS[0]), (255, 255, 255))      # latar putih
    _paint(photo, _mapped(INSIDE_PINS[1]), (110, 160, 190))      # biji kecokelatan
    _paint(photo, _mapped(INSIDE_PINS[2]), (200, 228, 238))      # biji pucat (terang tapi jenuh)
    good = AlignResult(H_TRUE.tolist(), 10, 10, True, "", "auto")
    s = process_item(init_state(synthetic_triplet), FakeSegmenter(), align_result=good)
    flags = {a.aid: a.flags for a in s.annotations}
    assert flags == {"p1": ["titik_di_latar"], "p2": [], "p3": []}
    assert s.status == "perlu_perhatian"
    # titik dipindah ke biji: flag dihitung ulang dan hilang
    a = s.annotations[0]
    a.point = list(_mapped(INSIDE_PINS[1]))
    s = resegment(s, "p1", FakeSegmenter())
    assert "titik_di_latar" not in s.annotations[0].flags


def test_on_background_patch():
    import cv2
    import numpy as np
    from alat_anotasi.segment import on_background
    img = np.zeros((40, 80, 3), np.uint8)
    img[:, :40] = (250, 250, 250)
    img[:, 40:] = (110, 160, 190)
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    assert on_background(hsv, (20, 20)) is True
    assert on_background(hsv, (60, 20)) is False
    assert on_background(hsv, (0, 0)) is True          # patch terpotong di tepi tetap dihitung
    assert on_background(hsv, (500, 500)) is False     # di luar gambar: bukan urusan flag ini


def test_process_item_never_touches_sudah_diekspor(synthetic_triplet):
    s = init_state(synthetic_triplet)
    s.status = "sudah_diekspor"
    out = process_item(s, FakeSegmenter())
    assert out.status == "sudah_diekspor" and out.annotations == []


def test_needs_processing_skips_sudah_diekspor_even_with_force(synthetic_triplet):
    from alat_anotasi.pipeline import needs_processing
    s = init_state(synthetic_triplet)
    s.status = "sudah_diekspor"
    assert not needs_processing(s) and not needs_processing(s, force=True)
