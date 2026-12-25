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
