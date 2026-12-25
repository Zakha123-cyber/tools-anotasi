import pytest

from alat_anotasi.pairing import extract_id, scan_dataset
from alat_anotasi.pinfile import Pin, load_pinfile
from conftest import REAL_DATASET


def test_extract_id_variants():
    assert extract_id("SCN_004.jpg") == 4
    assert extract_id("SCN-0004_ref.png") == 4
    assert extract_id("SCN-0612_coords.json") == 612
    assert extract_id("readme.txt") is None


def test_load_pinfile_with_bom_and_extra_keys(tmp_path):
    p = tmp_path / "SCN-0004_coords.json"
    p.write_text('\ufeff{"uid":"SCN-0004","new_key":1,"resolution":{"width":1408,"height":1408},'
                 '"pinpoints":[{"index":1,"class_name":"hull_beans","code":"HL","x_px":10,"y_px":20,'
                 '"x_norm":0.1,"y_norm":0.2}]}', encoding="utf-8")
    pf = load_pinfile(p)
    assert pf.uid == "SCN-0004" and pf.ref_size == (1408, 1408)
    assert pf.pins[0] == Pin(1, "hull_beans", "HL", 10.0, 20.0)
    assert pf.meta["new_key"] == 1
    assert "pinpoints" not in pf.meta


def _json(uid):
    return ('{"uid":"%s","resolution":{"width":10,"height":10},"pinpoints":[]}' % uid)


def test_scan_dataset_pairs_and_flags(tmp_path):
    from alat_anotasi import config
    for d in (config.PHOTO_DIR, config.REF_DIR, config.JSON_DIR):
        (tmp_path / d).mkdir()
    for i in (4, 5):
        (tmp_path / config.PHOTO_DIR / f"SCN_{i:03d}.jpg").write_bytes(b"x")
    (tmp_path / config.REF_DIR / "SCN-0004_ref.png").write_bytes(b"x")
    for i, uid in ((4, "SCN-0004"), (5, "SCN-0449"), (6, "SCN-0006")):
        (tmp_path / config.JSON_DIR / f"SCN-{i:04d}_coords.json").write_text(_json(uid), encoding="utf-8")
    trip = {t.item_id: t for t in scan_dataset(tmp_path)}
    assert list(trip) == [4, 5, 6]
    assert trip[4].flags == []
    assert "uid_tidak_cocok" in trip[5].flags and "ref_tidak_ada" in trip[5].flags
    assert "foto_tidak_ada" in trip[6].flags


@pytest.mark.skipif(not REAL_DATASET.exists(), reason="dataset asli tidak ada")
def test_real_dataset_tray003():
    # Dataset asli terus bertambah: cukup pastikan rantai TRAY-003 tetap terpasang bersih.
    trip = {t.item_id: t for t in scan_dataset(REAL_DATASET)}
    assert {4, 167, 532, 612} <= set(trip)
    assert all(trip[i].flags == [] for i in (4, 167, 532, 612))


@pytest.mark.parametrize("text", [
    '{"uid":4,"resolution":{"width":10,"height":10},"pinpoints":[]}',
    '{"uid":"SCN-0004","resolution":{"width":10,"height":10},"pinpoints":null}',
    '[1, 2, 3]',
    'bukan json',
    '{"uid":"SCN-0004","resolution":{"width":10,"height":10},"pinpoints":[5]}',
    '{"uid":"SCN-0004","resolution":{"width":10,"height":10},"pinpoints":'
    '[{"index":1,"class_name":"a","code":"A","x_px":"10","y_px":2}]}',
    '{"uid":"SCN-0004","resolution":null,"pinpoints":[]}',
    '{"uid":"SCN-0004","pinpoints":[]}',
])
def test_load_pinfile_rejects_bad_shapes(tmp_path, text):
    from alat_anotasi.pinfile import PinFileError
    p = tmp_path / "SCN-0004_coords.json"
    p.write_text(text, encoding="utf-8")
    with pytest.raises(PinFileError):
        load_pinfile(p)
    assert issubclass(PinFileError, ValueError)


def test_scan_dataset_flags_corrupt_json(tmp_path):
    from alat_anotasi import config
    for d in (config.PHOTO_DIR, config.REF_DIR, config.JSON_DIR):
        (tmp_path / d).mkdir()
    for i in (4, 5, 6):
        (tmp_path / config.PHOTO_DIR / f"SCN_{i:03d}.jpg").write_bytes(b"x")
        (tmp_path / config.REF_DIR / f"SCN-{i:04d}_ref.png").write_bytes(b"x")
    j = tmp_path / config.JSON_DIR
    (j / "SCN-0004_coords.json").write_text('{"uid":4,"resolution":{"width":1,"height":1},"pinpoints":[]}')
    (j / "SCN-0005_coords.json").write_text('{"uid":"SCN-0005","resolution":{"width":1,"height":1},"pinpoints":null}')
    (j / "SCN-0006_coords.json").write_text('[]')
    trip = {t.item_id: t for t in scan_dataset(tmp_path)}
    assert all(trip[i].flags == ["json_rusak"] for i in (4, 5, 6))
