from pathlib import Path

from alat_anotasi.store import Annotation, ItemState, Store


def sample_state():
    a = Annotation("p1", "Biji", "B", [10.0, 20.0], [[11.0, 21.0]], [], [1.0, 2.0, 3.0, 4.0, 5.0, 6.0],
                   ["tumpang_tindih"], "pin")
    b = Annotation("m1", "Biji", "B", [50.0, 60.0], [], [[1.0, 1.0]], None, [], "manual")
    return ItemState(7, "p.jpg", "r.png", "j.json", {"uid": "SCN-0007"}, [1728, 1728],
                     {"H": None, "n_good": 0, "n_inliers": 0, "ok": False, "reason": "x", "method": "auto"},
                     [a, b], "perlu_perhatian", ["penyelarasan_meragukan"], "")


def test_save_is_atomic_and_reloads(tmp_path):
    st = Store(tmp_path)
    s = sample_state()
    st.save(s)
    loaded = st.load(s.item_id)
    assert loaded == s
    assert all(isinstance(a, Annotation) for a in loaded.annotations)
    assert not list((tmp_path / "items").glob("*.tmp"))
    assert (tmp_path / "items" / "00007.json").exists()


def test_save_sets_updated_at_and_all(tmp_path):
    st = Store(tmp_path)
    s = sample_state()
    st.save(s)
    assert s.updated_at and "T" in s.updated_at
    s2 = sample_state()
    s2.item_id = 3
    st.save(s2)
    assert [x.item_id for x in st.all()] == [3, 7]
    assert st.load(99) is None


def test_save_keeps_backup_of_previous_version(tmp_path):
    st = Store(tmp_path)
    s = sample_state()
    st.save(s)
    s.status = "selesai"
    st.save(s)
    bak = tmp_path / "items" / "00007.json.bak"
    assert bak.exists()
    import json
    assert json.loads(bak.read_text(encoding="utf-8"))["status"] == "perlu_perhatian"
    assert st.load(7).status == "selesai"


def test_zero_filled_file_falls_back_to_bak(tmp_path):
    st = Store(tmp_path)
    s = sample_state()
    st.save(s)
    s.status = "selesai"
    st.save(s)
    p = tmp_path / "items" / "00007.json"
    p.write_bytes(b"\x00" * 500)
    loaded = st.load(7)
    assert loaded is not None and loaded.status == "perlu_perhatian"
    assert [x.item_id for x in st.all()] == [7]
    # simpan berikutnya tidak menimpa .bak yang baik dengan file rusak
    st.save(loaded)
    assert st.load(7).status == "perlu_perhatian"
    import json
    assert json.loads((tmp_path / "items" / "00007.json.bak").read_text(encoding="utf-8"))["status"] == "perlu_perhatian"


def test_corrupt_without_bak_renamed_and_none(tmp_path, caplog):
    st = Store(tmp_path)
    s = sample_state()
    st.save(s)
    s2 = sample_state()
    s2.item_id = 3
    st.save(s2)
    p = tmp_path / "items" / "00007.json"
    p.write_text('{"item_id": 7, "rusak', encoding="utf-8")
    assert st.load(7) is None
    assert not p.exists() and (tmp_path / "items" / "00007.json.corrupt").exists()
    assert "00007" in caplog.text
    assert [x.item_id for x in st.all()] == [3]


def test_all_survives_bad_files(tmp_path):
    st = Store(tmp_path)
    s = sample_state()
    st.save(s)
    (tmp_path / "items" / "00008.json").write_bytes(b"\x00\x00")
    assert [x.item_id for x in st.all()] == [7]


def test_schema_mismatch_raises_and_keeps_file(tmp_path):
    import pytest

    from alat_anotasi.store import StateFileError
    st = Store(tmp_path)
    st.save(sample_state())
    p = tmp_path / "items" / "00009.json"
    p.write_text('{"item_id": 9}', encoding="utf-8")
    with pytest.raises(StateFileError, match="00009.json"):
        st.load(9)
    assert p.exists() and not list((tmp_path / "items").glob("*.corrupt"))
    assert p.read_text(encoding="utf-8") == '{"item_id": 9}'
    # all() melewati file bermasalah (tanpa mengubahnya) dan broken() melaporkannya
    assert [x.item_id for x in st.all()] == [7]
    b = st.broken()
    assert len(b) == 1 and b[0]["file"] == "00009.json" and "00009.json" in b[0]["error"]
    assert p.exists() and not list((tmp_path / "items").glob("*.corrupt"))


def test_schema_mismatch_does_not_fall_back_to_bak(tmp_path):
    import pytest

    from alat_anotasi.store import StateFileError
    st = Store(tmp_path)
    s = sample_state()
    st.save(s)
    st.save(s)
    p = tmp_path / "items" / "00007.json"
    p.write_text('{"item_id": 7, "mystery": 1}', encoding="utf-8")
    with pytest.raises(StateFileError):
        st.load(7)
    assert p.exists() and not list((tmp_path / "items").glob("*.corrupt"))


def test_read_oserror_retries_then_raises_without_rename(tmp_path, monkeypatch):
    import pytest

    import alat_anotasi.store as store_mod
    st = Store(tmp_path)
    st.save(sample_state())
    p = tmp_path / "items" / "00007.json"
    real = Path.read_bytes
    calls = {"n": 0}

    def locked(self):
        if self.name == "00007.json":
            calls["n"] += 1
            raise PermissionError("dikunci")
        return real(self)

    monkeypatch.setattr(Path, "read_bytes", locked)
    monkeypatch.setattr(store_mod.time, "sleep", lambda s: None)
    with pytest.raises(PermissionError):
        st.load(7)
    assert calls["n"] == store_mod.READ_TRIES
    assert p.exists() and not list((tmp_path / "items").glob("*.corrupt"))


def test_read_oserror_transient_recovers(tmp_path, monkeypatch):
    import alat_anotasi.store as store_mod
    st = Store(tmp_path)
    st.save(sample_state())
    real = Path.read_bytes
    calls = {"n": 0}

    def flaky(self):
        if self.name == "00007.json":
            calls["n"] += 1
            if calls["n"] <= 2:
                raise PermissionError("dikunci")
        return real(self)

    monkeypatch.setattr(Path, "read_bytes", flaky)
    monkeypatch.setattr(store_mod.time, "sleep", lambda s: None)
    assert st.load(7).item_id == 7
    assert calls["n"] >= 3


def test_empty_file_counts_as_corrupt(tmp_path):
    st = Store(tmp_path)
    st.save(sample_state())
    p = tmp_path / "items" / "00007.json"
    p.write_bytes(b"")
    assert st.load(7) is None
    assert (tmp_path / "items" / "00007.json.corrupt").exists()


def test_save_retries_replace_on_permission_error(tmp_path, monkeypatch):
    import alat_anotasi.store as store_mod
    real = store_mod.os.replace
    calls = {"n": 0}

    def flaky(a, b):
        calls["n"] += 1
        if calls["n"] <= 2:
            raise PermissionError("dikunci")
        return real(a, b)

    monkeypatch.setattr(store_mod.os, "replace", flaky)
    monkeypatch.setattr(store_mod.time, "sleep", lambda s: None)
    st = Store(tmp_path)
    st.save(sample_state())
    assert st.load(7) is not None and calls["n"] >= 3


def test_load_old_format_state_without_meta_export(tmp_path):
    import json
    from dataclasses import asdict
    d = asdict(sample_state())
    d.pop("meta_export", None)
    p = tmp_path / "items" / "00007.json"
    p.parent.mkdir(parents=True)
    p.write_text(json.dumps(d), encoding="utf-8")
    loaded = Store(tmp_path).load(7)
    assert loaded is not None and loaded.meta_export is None and loaded.item_id == 7


def test_meta_export_roundtrip(tmp_path):
    st = Store(tmp_path)
    s = sample_state()
    s.meta_export = {"at": "2026-12-25T10:00:00+07:00", "folder": "20261225-100000"}
    st.save(s)
    assert st.load(7).meta_export == s.meta_export


def test_delete_removes_state_and_backup(tmp_path):
    from alat_anotasi.store import ItemState, Store
    s = Store(tmp_path)
    st = ItemState(7, None, None, None, {}, None, None, [], "belum_diproses", [], "")
    s.save(st)
    s.save(st)  # membuat .bak
    assert (s.dir / "00007.json.bak").exists()
    s.delete(7)
    assert s.load(7) is None and not (s.dir / "00007.json.bak").exists()
    s.delete(7)  # tidak ada file: tidak error
