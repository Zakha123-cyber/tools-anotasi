import alat_anotasi.batch as batch
import alat_anotasi.segment as segment
from alat_anotasi import config
from tests.conftest import FakeSegmenter, INSIDE_PINS, build_triplet


def test_batch_continues_after_item_failure(tmp_path, monkeypatch, capsys):
    root = tmp_path / "data"
    build_triplet(root, INSIDE_PINS, item_id=4)
    build_triplet(root, INSIDE_PINS, item_id=5)
    monkeypatch.setattr(config, "DATASET_ROOT", root)
    monkeypatch.setattr(config, "WORKSPACE", tmp_path / "ws")
    monkeypatch.setattr(segment, "SamSegmenter", FakeSegmenter)

    real = batch.process_item

    def flaky(state, segmenter, **kw):
        if state.item_id == 4:
            raise RuntimeError("meledak")
        return real(state, segmenter, **kw)

    monkeypatch.setattr(batch, "process_item", flaky)
    code = batch.main([])
    out = capsys.readouterr().out
    assert code != 0
    assert "[1/2] SCN-0004: GAGAL" in out and "meledak" in out
    assert "[2/2] SCN-0005:" in out and "GAGAL" not in out.split("[2/2]")[1]
    from alat_anotasi.store import Store
    st = Store(tmp_path / "ws")
    assert st.load(5).status != "belum_diproses"
    assert st.load(4).status == "belum_diproses"
