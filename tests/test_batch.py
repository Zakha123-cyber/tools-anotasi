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


def _setup(tmp_path, monkeypatch, ids=(4,)):
    root = tmp_path / "data"
    for i in ids:
        build_triplet(root, INSIDE_PINS, item_id=i)
    monkeypatch.setattr(config, "DATASET_ROOT", root)
    monkeypatch.setattr(config, "WORKSPACE", tmp_path / "ws")
    monkeypatch.setattr(segment, "SamSegmenter", FakeSegmenter)
    return root


def test_batch_reloads_state_and_skips_items_changed_meanwhile(tmp_path, monkeypatch, capsys):
    _setup(tmp_path, monkeypatch, ids=(4, 5))
    from alat_anotasi.store import Store
    store = Store(tmp_path / "ws")
    real = batch.process_item

    def first_then_mark_other_done(state, segmenter, **kw):
        out = real(state, segmenter, **kw)
        if state.item_id == 4:
            # selagi batch berjalan, pengguna menandai foto 5 selesai lewat server
            other = store.load(5)
            other.status = "selesai"
            store.save(other)
        return out

    monkeypatch.setattr(batch, "process_item", first_then_mark_other_done)
    assert batch.main([]) == 0
    out = capsys.readouterr().out
    assert "SCN-0005" in out and "dilewati" in out
    st5 = store.load(5)
    assert st5.status == "selesai" and st5.annotations == []
    assert store.load(4).status == "belum_dicek"
    assert not (tmp_path / "ws" / ".batch.lock").exists()


def test_batch_refuses_while_server_runs(tmp_path, monkeypatch, capsys):
    _setup(tmp_path, monkeypatch)
    from alat_anotasi import locks
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / locks.SERVER_LOCK).write_text("424242", encoding="ascii")
    monkeypatch.setattr(locks, "pid_alive", lambda pid: pid == 424242)
    assert batch.main([]) == 2
    assert "server" in capsys.readouterr().out.lower()
    assert not (ws / locks.BATCH_LOCK).exists()
    # PID mati = kunci basi, batch jalan
    monkeypatch.setattr(locks, "pid_alive", lambda pid: False)
    assert batch.main([]) == 0
    assert not (ws / locks.BATCH_LOCK).exists()


def test_batch_refuses_second_batch(tmp_path, monkeypatch, capsys):
    _setup(tmp_path, monkeypatch)
    from alat_anotasi import locks
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / locks.BATCH_LOCK).write_text("515151", encoding="ascii")
    monkeypatch.setattr(locks, "pid_alive", lambda pid: pid == 515151)
    assert batch.main([]) == 2
    assert (ws / locks.BATCH_LOCK).read_text(encoding="ascii") == "515151"


def test_batch_holds_lock_while_processing(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    import os
    from alat_anotasi import locks
    seen = []
    real = batch.process_item

    def spy(state, segmenter, **kw):
        seen.append(locks.read_pid(tmp_path / "ws" / locks.BATCH_LOCK))
        return real(state, segmenter, **kw)

    monkeypatch.setattr(batch, "process_item", spy)
    assert batch.main([]) == 0
    assert seen == [os.getpid()]
    assert not (tmp_path / "ws" / locks.BATCH_LOCK).exists()


def test_pid_alive_self_and_dead():
    import os
    import subprocess
    import sys
    from alat_anotasi.locks import pid_alive
    assert pid_alive(os.getpid())
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    assert not pid_alive(p.pid)
    assert not pid_alive(0)


def test_stdout_reconfigured(monkeypatch):
    import io
    import sys
    raw = io.BytesIO()
    out = io.TextIOWrapper(raw, encoding="cp1252", errors="strict")
    monkeypatch.setattr(sys, "stdout", out)
    batch.safe_console()
    print("panah → dan emoji 🚀")
    out.flush()
    assert b"panah ? dan emoji ?" in raw.getvalue()


def test_batch_force_skips_sudah_diekspor(tmp_path, monkeypatch, capsys):
    _setup(tmp_path, monkeypatch)
    from alat_anotasi.store import Store
    assert batch.main([]) == 0
    store = Store(tmp_path / "ws")
    s = store.load(4)
    s.status = "sudah_diekspor"
    store.save(s)
    before = store.load(4)
    assert batch.main(["--force"]) == 0
    assert store.load(4) == before


def test_batch_repairs_blocked_state_when_json_arrives(tmp_path, monkeypatch):
    root = _setup(tmp_path, monkeypatch)
    from alat_anotasi.pairing import scan_dataset
    from alat_anotasi.pipeline import init_state
    from alat_anotasi.store import Store
    store = Store(tmp_path / "ws")
    t = scan_dataset(root)[0]
    t.json, t.flags = None, ["json_tidak_ada"]
    store.save(init_state(t))  # status lama: JSON belum ada saat pertama dipindai
    assert store.load(4).status == "pasangan_bermasalah"
    assert batch.main([]) == 0
    st = store.load(4)
    assert st.status not in ("pasangan_bermasalah", "belum_diproses") and st.annotations
