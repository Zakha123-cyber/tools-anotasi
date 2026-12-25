import json

from alat_anotasi.export import export_coco
from alat_anotasi.store import Annotation, ItemState, Store

SQUARE = [10, 10, 50, 10, 50, 50, 10, 50]


def make_state(tmp_path, item_id, split="Train", status="selesai", anns=None,
               photo=True, name=None):
    name = name or f"SCN_{item_id:03d}.jpg"
    p = tmp_path / "src" / name
    p.parent.mkdir(exist_ok=True)
    if photo:
        p.write_bytes(b"fakejpg")
    if anns is None:
        anns = [Annotation(aid="a1", class_name="Biji", code="B", point=[1, 1], polygon=SQUARE)]
    return ItemState(item_id=item_id, photo=str(p), ref=None, json=None,
                     meta={"rekomendasi_split": split}, photo_size=[100, 80], align=None,
                     annotations=anns, status=status, flags=[], updated_at="")


def make_store(tmp_path, *states):
    store = Store(tmp_path / "ws")
    for s in states:
        store.save(s)
    return store


def load(out, split):
    return json.loads((out / split / "_annotations.coco.json").read_text(encoding="utf-8"))


def test_only_done_exported(tmp_path):
    store = make_store(tmp_path, make_state(tmp_path, 1),
                       make_state(tmp_path, 2, status="belum_dicek"))
    out = export_coco(store, tmp_path / "out")
    coco = load(out, "train")
    assert len(coco["images"]) == 1
    assert (out / "train" / "SCN_001.jpg").exists()
    assert not (out / "train" / "SCN_002.jpg").exists()


def test_statuses_param_selects_statuses(tmp_path):
    store = make_store(tmp_path, make_state(tmp_path, 1),
                       make_state(tmp_path, 2, status="belum_dicek"))
    out = export_coco(store, tmp_path / "out", statuses=("selesai", "belum_dicek"))
    assert len(load(out, "train")["images"]) == 2


def test_split_mapping_and_shared_categories(tmp_path):
    a = make_state(tmp_path, 1, "Train")
    b = make_state(tmp_path, 2, "Validation", anns=[
        Annotation(aid="a1", class_name="Cacat", code="C", point=[1, 1], polygon=SQUARE)])
    c = make_state(tmp_path, 3, "TEST")
    out = export_coco(make_store(tmp_path, a, b, c), tmp_path / "out", statuses=("selesai", "belum_dicek"))
    assert (out / "valid" / "_annotations.coco.json").exists()
    assert (out / "test" / "_annotations.coco.json").exists()
    cats = [load(out, s)["categories"] for s in ("train", "valid", "test")]
    assert cats[0] == cats[1] == cats[2]
    assert [c["name"] for c in cats[0]] == ["Biji", "Cacat"]
    assert [c["id"] for c in cats[0]] == [1, 2]


def test_empty_split_has_no_folder_json(tmp_path):
    out = export_coco(make_store(tmp_path, make_state(tmp_path, 1)), tmp_path / "out")
    assert not (out / "valid").exists() or not (out / "valid" / "_annotations.coco.json").exists()


def test_unknown_split_goes_to_train_with_warning(tmp_path):
    store = make_store(tmp_path, make_state(tmp_path, 1, "Aneh"))
    out = export_coco(store, tmp_path / "out")
    assert len(load(out, "train")["images"]) == 1
    assert "Aneh" in (out / "export_report.txt").read_text(encoding="utf-8")


def test_bbox_area_from_polygon_in_photo_frame(tmp_path):
    out = export_coco(make_store(tmp_path, make_state(tmp_path, 1)), tmp_path / "out")
    coco = load(out, "train")
    ann = coco["annotations"][0]
    assert ann["bbox"] == [10, 10, 40, 40] and ann["area"] == 1600
    assert ann["segmentation"] == [SQUARE] and ann["iscrowd"] == 0
    assert ann["id"] == 1 and ann["image_id"] == coco["images"][0]["id"] == 1
    img = coco["images"][0]
    assert (img["width"], img["height"], img["file_name"]) == (100, 80, "SCN_001.jpg")


def test_annotation_without_polygon_skipped_and_reported(tmp_path):
    anns = [Annotation(aid="a1", class_name="Biji", code="B", point=[1, 1], polygon=SQUARE),
            Annotation(aid="a2", class_name="Biji", code="B", point=[1, 1], polygon=None)]
    out = export_coco(make_store(tmp_path, make_state(tmp_path, 7, anns=anns)), tmp_path / "out")
    assert len(load(out, "train")["annotations"]) == 1
    report = (out / "export_report.txt").read_text(encoding="utf-8")
    assert "7" in report and "a2" in report


def test_image_without_annotations_still_exported(tmp_path):
    out = export_coco(make_store(tmp_path, make_state(tmp_path, 1, anns=[])), tmp_path / "out")
    coco = load(out, "train")
    assert len(coco["images"]) == 1 and coco["annotations"] == []


def test_missing_photo_skipped_and_reported(tmp_path):
    store = make_store(tmp_path, make_state(tmp_path, 1), make_state(tmp_path, 2, photo=False))
    out = export_coco(store, tmp_path / "out")
    assert len(load(out, "train")["images"]) == 1
    assert "SCN_002.jpg" in (out / "export_report.txt").read_text(encoding="utf-8")


def test_source_photo_untouched_and_unique_folder(tmp_path):
    st = make_state(tmp_path, 1)
    store = make_store(tmp_path, st)
    o1 = export_coco(store, tmp_path / "out")
    o2 = export_coco(store, tmp_path / "out")
    assert o1 != o2 and o1.parent == o2.parent
    from pathlib import Path
    assert Path(st.photo).read_bytes() == b"fakejpg"


def test_report_counts(tmp_path):
    out = export_coco(make_store(tmp_path, make_state(tmp_path, 1)), tmp_path / "out")
    report = (out / "export_report.txt").read_text(encoding="utf-8")
    assert "train: 1 gambar, 1 anotasi" in report


def test_same_source_file_twice_exported_once_and_reported(tmp_path):
    a = make_state(tmp_path, 1)
    b = make_state(tmp_path, 2)
    b.photo = a.photo
    out = export_coco(make_store(tmp_path, a, b), tmp_path / "out")
    coco = load(out, "train")
    assert len(coco["images"]) == 1
    report = (out / "export_report.txt").read_text(encoding="utf-8")
    assert "Foto 2" in report and "sudah diekspor" in report


def test_same_name_different_source_renamed_and_reported(tmp_path):
    a = make_state(tmp_path, 1, name="foto.jpg")
    b = make_state(tmp_path, 2, name="x.jpg")
    other = tmp_path / "src2" / "foto.jpg"
    other.parent.mkdir()
    other.write_bytes(b"other")
    b.photo = str(other)
    c = make_state(tmp_path, 3, name="y.jpg")
    other3 = tmp_path / "src3" / "foto.jpg"
    other3.parent.mkdir()
    other3.write_bytes(b"third")
    c.photo = str(other3)
    out = export_coco(make_store(tmp_path, a, b, c), tmp_path / "out")
    coco = load(out, "train")
    names = [i["file_name"] for i in coco["images"]]
    assert names == ["foto.jpg", "foto_2.jpg", "foto_3.jpg"]
    assert (out / "train" / "foto.jpg").read_bytes() == b"fakejpg"
    assert (out / "train" / "foto_2.jpg").read_bytes() == b"other"
    assert (out / "train" / "foto_3.jpg").read_bytes() == b"third"
    report = (out / "export_report.txt").read_text(encoding="utf-8")
    assert "foto_2.jpg" in report


def test_export_skips_and_reports_broken_state(tmp_path):
    store = make_store(tmp_path, make_state(tmp_path, 1))
    (tmp_path / "ws" / "items" / "00002.json").write_text('{"item_id": 2}', encoding="utf-8")
    stats = {}
    out = export_coco(store, tmp_path / "out", stats=stats)
    assert len(load(out, "train")["images"]) == 1
    assert stats["n_broken"] == 1
    rep = (out / "export_report.txt").read_text(encoding="utf-8")
    assert "00002.json" in rep and "bermasalah" in rep


def test_export_stats_lists_only_items_actually_written(tmp_path):
    ok = make_state(tmp_path, 1)
    missing = make_state(tmp_path, 2, photo=False)
    dup_a = make_state(tmp_path, 3, name="same.jpg")
    dup_b = make_state(tmp_path, 4, name="other.jpg")
    dup_b.photo = dup_a.photo
    other = make_state(tmp_path, 5, status="belum_dicek")
    stats = {}
    export_coco(make_store(tmp_path, ok, missing, dup_a, dup_b, other), tmp_path / "out", stats=stats)
    assert sorted(stats["exported_ids"]) == [1, 3]
    assert stats["folder"]


def test_export_includes_sudah_diekspor_only_when_asked(tmp_path):
    store = make_store(tmp_path, make_state(tmp_path, 1),
                       make_state(tmp_path, 2, status="sudah_diekspor"))
    s1, s2 = {}, {}
    export_coco(store, tmp_path / "o1", stats=s1)
    export_coco(store, tmp_path / "o2", statuses=("selesai", "sudah_diekspor"), stats=s2)
    assert s1["exported_ids"] == [1] and sorted(s2["exported_ids"]) == [1, 2]
