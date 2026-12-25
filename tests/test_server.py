import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from alat_anotasi import config
from alat_anotasi.server import create_app
from alat_anotasi.store import Store
from tests.conftest import FakeSegmenter, H_TRUE, INSIDE_PINS, build_triplet


def true_pairs():
    pts = [(100, 100), (1200, 150), (200, 1250), (1100, 1200)]
    out = []
    for x, y in pts:
        v = H_TRUE @ [x, y, 1]
        out.append([x, y, float(v[0] / v[2]), float(v[1] / v[2])])
    return out


HOSTS = ["testserver"]


def wait_done(c):
    for _ in range(200):
        j = c.get("/api/process").json()
        if not j["running"]:
            return j
        time.sleep(0.05)
    raise AssertionError("batch tidak selesai")


def make(tmp_path, blank=False, process=True):
    ds = tmp_path / "ds"
    build_triplet(ds, INSIDE_PINS, blank_ref=blank)
    store = Store(tmp_path / "ws")
    app = create_app(store, ds, FakeSegmenter, allowed_hosts=HOSTS)
    c = TestClient(app)
    if process:
        assert c.post("/api/process", json={}).json()["started"] is True
        wait_done(c)
    return c, store, ds


@pytest.fixture
def client(tmp_path):
    return make(tmp_path)[0]


@pytest.fixture
def client_blank_ref(tmp_path):
    return make(tmp_path, blank=True)[0]


def test_root_and_static(client):
    assert client.get("/").status_code == 200
    assert client.get("/static/index.html").status_code == 200


def test_startup_creates_state_without_overwriting(tmp_path):
    c, store, ds = make(tmp_path)
    assert len(store.load(4).annotations) == 3
    c2 = TestClient(create_app(store, ds, FakeSegmenter, allowed_hosts=HOSTS))
    assert len(store.load(4).annotations) == 3
    assert c2.get("/api/items").json()[0]["n_annotations"] == 3


def test_list_and_get(client):
    items = client.get("/api/items").json()
    assert len(items) == 1
    it = items[0]
    assert it["item_id"] == 4 and it["uid"] == "SCN-0004" and it["status"] == "belum_dicek"
    assert {"flags", "n_annotations", "n_flagged", "tray_group_id", "step_in_tray",
            "split", "inliers", "n_pins", "n_no_polygon"} <= set(it)
    assert it["n_pins"] == 3 and it["n_no_polygon"] == 0
    r = client.get("/api/items/4").json()
    assert len(r["annotations"]) == 3
    assert r["n_pins"] == 3 and r["n_no_polygon"] == 0
    assert r["classes"] == [{"class_name": "Biji", "code": "B"}]
    assert client.get("/api/items/99").status_code == 404
    assert client.get("/api/items/4/photo").status_code == 200
    assert client.get("/api/items/4/ref").status_code == 200
    assert client.get("/api/items/99/photo").status_code == 404


def test_move_point_resegments(client):
    r = client.post("/api/items/4/annotations/p1/point", json={"x": 1000, "y": 1000})
    assert r.status_code == 200
    a = next(a for a in r.json()["annotations"] if a["aid"] == "p1")
    xs, ys = a["polygon"][0::2], a["polygon"][1::2]
    assert 970 < min(xs) and max(xs) < 1030 and 970 < min(ys) and max(ys) < 1030
    assert client.post("/api/items/4/annotations/zz/point", json={"x": 1, "y": 1}).status_code == 404
    assert client.post("/api/items/4/annotations/p1/point", json={"x": "a"}).status_code == 422


def test_refine(client):
    r = client.post("/api/items/4/annotations/p1/refine",
                    json={"pos": [[10, 10]], "neg": [[20, 20]]})
    a = next(a for a in r.json()["annotations"] if a["aid"] == "p1")
    assert a["pos_extra"] == [[10, 10]] and a["neg_extra"] == [[20, 20]]


def test_add_delete_change_class(client):
    r = client.post("/api/items/4/annotations", json={"x": 800, "y": 800, "class_name": "Biji"})
    assert r.status_code == 200
    new = [a for a in r.json()["annotations"] if a["source"] == "manual"]
    assert [a["aid"] for a in new] == ["m1"] and new[0]["code"] == "B" and new[0]["polygon"]
    r = client.post("/api/items/4/annotations", json={"x": 100, "y": 100, "class_name": "Biji"})
    assert "m2" in [a["aid"] for a in r.json()["annotations"]]
    assert client.post("/api/items/4/annotations",
                       json={"x": 1, "y": 1, "class_name": "Ngawur"}).status_code == 400
    r = client.patch("/api/items/4/annotations/m1", json={"class_name": "Biji"})
    assert r.status_code == 200
    assert client.patch("/api/items/4/annotations/m1", json={"class_name": "Ngawur"}).status_code == 400
    r = client.patch("/api/items/4/annotations/m1", json={"polygon": [0, 0, 10, 0, 10, 10]})
    assert next(a for a in r.json()["annotations"] if a["aid"] == "m1")["polygon"] == [0, 0, 10, 0, 10, 10]
    assert client.patch("/api/items/4/annotations/m1", json={}).status_code in (400, 422)
    r = client.delete("/api/items/4/annotations/m1")
    assert "m1" not in [a["aid"] for a in r.json()["annotations"]]
    assert client.delete("/api/items/4/annotations/m1").status_code == 404


def test_mutation_keeps_selesai(client):
    assert client.post("/api/items/4/status", json={"status": "selesai"}).json()["status"] == "selesai"
    r = client.post("/api/items/4/annotations/p1/point", json={"x": 900, "y": 900})
    assert r.json()["status"] == "selesai"


def test_mutation_status_recomputed(client):
    r = client.post("/api/items/4/annotations/p1/point", json={"x": 5000, "y": 5000})
    assert r.json()["status"] == "perlu_perhatian"
    r = client.post("/api/items/4/annotations/p1/point", json={"x": 900, "y": 900})
    assert r.json()["status"] == "belum_dicek"


def test_manual_align_endpoint(client_blank_ref):
    client = client_blank_ref
    assert client.get("/api/items/4").json()["status"] == "perlu_perhatian"
    r = client.post("/api/items/4/align/manual", json={"pairs": true_pairs()})
    assert r.status_code == 200 and r.json()["align"]["method"] == "manual"
    assert r.json()["status"] == "belum_dicek"
    r = client.post("/api/items/4/align/manual", json={"pairs": true_pairs()[:3]})
    assert r.status_code == 400 and "4" in r.json()["detail"]


def test_manual_align_resets_selesai(client):
    client.post("/api/items/4/status", json={"status": "selesai"})
    r = client.post("/api/items/4/align/manual", json={"pairs": true_pairs()})
    assert r.json()["status"] != "selesai"


def test_status_only_allowed_values(client):
    assert client.post("/api/items/4/status", json={"status": "pasangan_bermasalah"}).status_code == 400
    assert client.post("/api/items/4/status", json={"status": "selesai"}).json()["status"] == "selesai"
    assert client.post("/api/items/4/status", json={"status": "belum_dicek"}).json()["status"] == "belum_dicek"


def test_pair_validation_and_rebuild(client, tmp_path):
    ds = tmp_path / "ds"
    for bad in ("../x.png", "a/b.png", "a\\b.png", "tidak_ada.png", "C:x.png", "x.png:ads",
                "C:SCN-0004_ref.png", "SCN-0004_ref.png:ads", "..", "."):
        assert client.post("/api/items/4/pair", json={"ref": bad}).status_code == 400
    ref_name = next((ds / config.REF_DIR).iterdir()).name
    r = client.post("/api/items/4/pair", json={"ref": ref_name})
    assert r.status_code == 200
    assert r.json()["status"] == "belum_diproses" and r.json()["annotations"] == []


def test_export_endpoint(client, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "EXPORT_DIR", tmp_path / "out")
    client.post("/api/items/4/status", json={"status": "selesai"})
    r = client.post("/api/export", json={"only_done": True})
    assert r.status_code == 200
    j = r.json()
    assert j["n_images"] == 1 and j["n_annotations"] == 3 and Path(j["path"]).is_dir()
    assert j["n_skipped_annotations"] == 0 and j["n_missing_photos"] == 0


def test_mutation_persists_after_new_app(tmp_path):
    c, store, ds = make(tmp_path)
    c.post("/api/items/4/annotations/p1/point", json={"x": 1000, "y": 1000})
    c2 = TestClient(create_app(store, ds, FakeSegmenter, allowed_hosts=HOSTS))
    a = next(a for a in c2.get("/api/items/4").json()["annotations"] if a["aid"] == "p1")
    assert a["point"] == [1000, 1000]


def test_process_second_post_and_errors(tmp_path):
    ds = tmp_path / "ds"
    build_triplet(ds, INSIDE_PINS)
    store = Store(tmp_path / "ws")

    class Slow(FakeSegmenter):
        def segment(self, pos, neg):
            time.sleep(0.3)
            raise RuntimeError("meledak")

    c = TestClient(create_app(store, ds, Slow, allowed_hosts=HOSTS))
    assert c.post("/api/process", json={}).json() == {"started": True}
    assert c.post("/api/process", json={}).json() == {"started": False}
    j = wait_done(c)
    assert j["total"] == 1 and j["errors"][0]["item_id"] == 4 and "meledak" in j["errors"][0]["message"]


def test_mutations_rejected_on_unprocessed_and_problem(tmp_path):
    c, store, ds = make(tmp_path, process=False)
    assert c.get("/api/items/4").json()["status"] == "belum_diproses"
    calls = [
        lambda: c.post("/api/items/4/annotations", json={"x": 5, "y": 5, "class_name": "Biji"}),
        lambda: c.post("/api/items/4/annotations/p1/point", json={"x": 5, "y": 5}),
        lambda: c.post("/api/items/4/annotations/p1/refine", json={"pos": [[1, 1]]}),
        lambda: c.patch("/api/items/4/annotations/p1", json={"class_name": "Biji"}),
        lambda: c.delete("/api/items/4/annotations/p1"),
    ]
    for call in calls:
        r = call()
        assert r.status_code == 400 and "belum diproses" in r.json()["detail"]
        assert store.load(4).status == "belum_diproses"
    st = store.load(4)
    st.status = "pasangan_bermasalah"
    store.save(st)
    for call in calls:
        r = call()
        assert r.status_code == 400 and "bermasalah" in r.json()["detail"]
        assert store.load(4).status == "pasangan_bermasalah"


def test_index_served(client):
    import re
    r = client.get("/")
    assert r.status_code == 200 and "<canvas" in r.text
    assets = re.findall(r'(?:src|href)="(/static/[^"]+)"', r.text)
    assert "/static/app.js" in assets and "/static/style.css" in assets
    for a in assets:
        assert client.get(a).status_code == 200, a


def test_pins_endpoint(tmp_path):
    c, store, ds = make(tmp_path, process=False)
    pins = c.get("/api/items/4/pins").json()
    assert [p["index"] for p in pins] == [1, 2, 3]
    assert pins[1] == {"index": 2, "class_name": "Biji", "code": "B", "x": 600.0, "y": 700.0}
    assert c.get("/api/items/99/pins").status_code == 404
    st = store.load(4)
    st.json = None
    store.save(st)
    assert c.get("/api/items/4/pins").status_code == 404


def test_files_endpoint(client, tmp_path):
    ds = tmp_path / "ds"
    (ds / config.PHOTO_DIR / "subfolder").mkdir()
    j = client.get("/api/files").json()
    assert j == {"photos": ["SCN_004.jpg"], "refs": ["SCN-0004_ref.png"],
                 "jsons": ["SCN-0004_coords.json"]}


def test_parse_args_defaults_and_overrides(tmp_path):
    from alat_anotasi.server import parse_args
    a = parse_args([])
    assert a.port == 8765 and a.dataset == config.DATASET_ROOT
    assert a.workspace == config.WORKSPACE and a.export_dir == config.EXPORT_DIR
    assert a.no_browser is False
    b = parse_args(["--no-browser", "--port", "9000", "--workspace", str(tmp_path),
                    "--export-dir", str(tmp_path / "e")])
    assert b.no_browser and b.port == 9000 and b.workspace == tmp_path
    assert b.export_dir == tmp_path / "e"


def test_export_dir_argument(tmp_path):
    ds = tmp_path / "ds"
    build_triplet(ds, INSIDE_PINS)
    c = TestClient(create_app(Store(tmp_path / "ws"), ds, FakeSegmenter,
                              export_dir=tmp_path / "out", allowed_hosts=HOSTS))
    c.post("/api/process", json={})
    wait_done(c)
    c.post("/api/items/4/status", json={"status": "selesai"})
    r = c.post("/api/export", json={"mode": "baru"}).json()
    assert Path(r["path"]).parent == tmp_path / "out" and r["n_images"] == 1


@pytest.mark.slow
def test_e2e_script():
    import subprocess
    import sys
    r = subprocess.run([sys.executable, str(config.ROOT / "tools" / "e2e_check.py")],
                       capture_output=True, text=True, timeout=1800)
    assert r.returncode == 0, r.stdout + r.stderr


def _write_json(ds, name, text):
    (ds / config.JSON_DIR / name).write_text(text, encoding="utf-8")


def test_server_starts_with_bad_jsons(tmp_path):
    ds = tmp_path / "ds"
    build_triplet(ds, INSIDE_PINS)
    for i, text in ((5, '{"uid":5,"resolution":{"width":10,"height":10},"pinpoints":[]}'),
                    (6, '{"uid":"SCN-0006","resolution":{"width":10,"height":10},"pinpoints":null}'),
                    (7, '[1, 2]')):
        build_triplet(ds, INSIDE_PINS, item_id=i)
        _write_json(ds, f"SCN-{i:04d}_coords.json", text)
    store = Store(tmp_path / "ws")
    c = TestClient(create_app(store, ds, FakeSegmenter, allowed_hosts=HOSTS))
    items = {it["item_id"]: it for it in c.get("/api/items").json()}
    assert items[4]["status"] == "belum_diproses" and items[4]["flags"] == []
    for i in (5, 6, 7):
        assert items[i]["status"] == "pasangan_bermasalah" and items[i]["flags"] == ["json_rusak"]
        assert items[i]["n_pins"] is None
        assert c.get(f"/api/items/{i}/pins").status_code == 404
    assert c.get("/api/items/4").json()["classes"] == [{"class_name": "Biji", "code": "B"}]
    assert c.post("/api/process", json={}).json()["started"] is True
    j = wait_done(c)
    assert j["total"] == 1 and not j["errors"]


def test_start_process_resets_running_on_failure(tmp_path, monkeypatch):
    import alat_anotasi.server as server
    c, store, ds = make(tmp_path, process=False)
    c = TestClient(c.app, raise_server_exceptions=False)

    def boom(root):
        raise RuntimeError("scan gagal")

    monkeypatch.setattr(server, "scan_dataset", boom)
    assert c.post("/api/process", json={}).status_code == 500
    assert c.get("/api/process").json()["running"] is False
    monkeypatch.undo()
    assert c.post("/api/process", json={}).json()["started"] is True
    wait_done(c)


def test_pair_mismatched_uid_becomes_uid_diabaikan(tmp_path):
    c, store, ds = make(tmp_path, process=False)
    other = ('{"uid":"SCN-0449","resolution":{"width":1408,"height":1408},"pinpoints":'
             '[{"index":1,"class_name":"Biji","code":"B","x_px":300,"y_px":300}]}')
    _write_json(ds, "lain_coords.json", other)
    r = c.post("/api/items/4/pair", json={"json": "lain_coords.json"})
    assert r.status_code == 200
    j = r.json()
    assert j["flags"] == ["uid_diabaikan"] and j["status"] == "belum_diproses"
    assert c.post("/api/process", json={"ids": [4]}).json()["started"] is True
    wait_done(c)
    st = c.get("/api/items/4").json()
    assert len(st["annotations"]) == 1 and st["status"] == "belum_dicek"
    assert st["flags"] == ["uid_diabaikan"]


def test_pair_clears_uid_tidak_cocok_from_scan(tmp_path):
    ds = tmp_path / "ds"
    build_triplet(ds, INSIDE_PINS)
    text = (ds / config.JSON_DIR / "SCN-0004_coords.json").read_text(encoding="utf-8")
    _write_json(ds, "SCN-0004_coords.json", text.replace("SCN-0004", "SCN-0449"))
    store = Store(tmp_path / "ws")
    c = TestClient(create_app(store, ds, FakeSegmenter, allowed_hosts=HOSTS))
    st = c.get("/api/items/4").json()
    assert st["status"] == "pasangan_bermasalah" and st["flags"] == ["uid_tidak_cocok"]
    r = c.post("/api/items/4/pair", json={"json": "SCN-0004_coords.json"}).json()
    assert r["status"] == "belum_diproses" and r["flags"] == ["uid_diabaikan"]


def test_pair_corrupt_json_flags_json_rusak(tmp_path):
    c, store, ds = make(tmp_path, process=False)
    _write_json(ds, "rusak.json", '{"uid": ')
    r = c.post("/api/items/4/pair", json={"json": "rusak.json"})
    assert r.status_code == 200
    assert r.json()["status"] == "pasangan_bermasalah" and r.json()["flags"] == ["json_rusak"]


def test_missing_ref_flow(tmp_path):
    ds = tmp_path / "ds"
    build_triplet(ds, INSIDE_PINS)
    next((ds / config.REF_DIR).iterdir()).unlink()
    store = Store(tmp_path / "ws")
    c = TestClient(create_app(store, ds, FakeSegmenter, allowed_hosts=HOSTS))
    st = c.get("/api/items/4").json()
    assert st["status"] == "belum_diproses" and st["flags"] == ["ref_tidak_ada"]
    assert c.post("/api/process", json={}).json()["started"] is True
    wait_done(c)
    st = c.get("/api/items/4").json()
    assert st["status"] == "perlu_perhatian" and "penyelarasan_meragukan" in st["flags"]
    assert st["annotations"] == [] and st["n_pins"] == 3
    r = c.post("/api/items/4/align/manual", json={"pairs": true_pairs()})
    assert r.status_code == 200
    st = r.json()
    assert [a["aid"] for a in st["annotations"]] == ["p1", "p2", "p3"]
    assert st["align"]["method"] == "manual" and "penyelarasan_meragukan" not in st["flags"]


def test_old_state_blocked_only_by_ref_is_unblocked_on_start(tmp_path):
    c, store, ds = make(tmp_path, process=False)
    st = store.load(4)
    st.status, st.flags = "pasangan_bermasalah", ["ref_tidak_ada"]
    store.save(st)
    c2 = TestClient(create_app(store, ds, FakeSegmenter, allowed_hosts=HOSTS))
    assert c2.get("/api/items/4").json()["status"] == "belum_diproses"


def test_n_no_polygon_and_n_pins(client):
    r = client.post("/api/items/4/annotations/p1/point", json={"x": 5000, "y": 5000}).json()
    assert r["n_no_polygon"] == 1 and r["n_pins"] == 3
    r = client.delete("/api/items/4/annotations/p2").json()
    assert r["n_pins"] == 3 and sum(a["source"] == "pin" for a in r["annotations"]) == 2
    it = client.get("/api/items").json()[0]
    assert it["n_no_polygon"] == 1 and it["n_pins"] == 3


def test_export_reports_skipped_and_missing(tmp_path):
    c, store, ds = make(tmp_path)
    c = TestClient(create_app(store, ds, FakeSegmenter, export_dir=tmp_path / "out",
                              allowed_hosts=HOSTS))
    c.post("/api/items/4/annotations/p1/point", json={"x": 5000, "y": 5000})
    c.post("/api/items/4/status", json={"status": "selesai"})
    j = c.post("/api/export", json={"only_done": True}).json()
    assert j["n_images"] == 1 and j["n_annotations"] == 2
    assert j["n_skipped_annotations"] == 1 and j["n_missing_photos"] == 0
    st = store.load(4)
    st.photo = str(tmp_path / "hilang.jpg")
    store.save(st)
    j = c.post("/api/export", json={"mode": "ulang"}).json()
    assert j["n_images"] == 0 and j["n_missing_photos"] == 1


def test_batch_lock_blocks_mutations(tmp_path):
    from alat_anotasi import locks
    ds = tmp_path / "ds"
    build_triplet(ds, INSIDE_PINS)
    store = Store(tmp_path / "ws")
    alive = {"v": False}
    c = TestClient(create_app(store, ds, FakeSegmenter, allowed_hosts=HOSTS,
                              pid_alive=lambda pid: alive["v"] and pid == 777))
    c.post("/api/process", json={})
    wait_done(c)
    (tmp_path / "ws" / locks.BATCH_LOCK).write_text("777", encoding="ascii")
    alive["v"] = True
    calls = [
        lambda: c.post("/api/process", json={}),
        lambda: c.post("/api/items/4/annotations", json={"x": 5, "y": 5, "class_name": "Biji"}),
        lambda: c.post("/api/items/4/annotations/p1/point", json={"x": 5, "y": 5}),
        lambda: c.post("/api/items/4/annotations/p1/refine", json={"pos": [[1, 1]]}),
        lambda: c.patch("/api/items/4/annotations/p1", json={"class_name": "Biji"}),
        lambda: c.delete("/api/items/4/annotations/p1"),
        lambda: c.post("/api/items/4/align/manual", json={"pairs": true_pairs()}),
        lambda: c.post("/api/items/4/pair", json={"ref": "SCN-0004_ref.png"}),
        lambda: c.post("/api/items/4/status", json={"status": "selesai"}),
    ]
    before = store.load(4)
    for call in calls:
        r = call()
        assert r.status_code == 409 and "Batch terminal sedang berjalan" in r.json()["detail"]
    assert store.load(4) == before
    assert c.get("/api/items/4").status_code == 200
    alive["v"] = False  # kunci basi (PID mati) dianggap tidak ada
    assert c.post("/api/items/4/status", json={"status": "selesai"}).status_code == 200


def test_trusted_hosts(tmp_path):
    ds = tmp_path / "ds"
    build_triplet(ds, INSIDE_PINS)
    app = create_app(Store(tmp_path / "ws"), ds, FakeSegmenter)
    assert TestClient(app).get("/api/items").status_code == 400
    assert TestClient(app, base_url="http://evil.example:8765").get("/api/items").status_code == 400
    assert TestClient(app, base_url="http://127.0.0.1:8765").get("/api/items").status_code == 200
    assert TestClient(app, base_url="http://localhost:9999").get("/api/items").status_code == 200


def test_main_holds_server_lock(tmp_path, monkeypatch):
    import os

    import uvicorn

    import alat_anotasi.segment as segment
    from alat_anotasi import locks, server
    ds = tmp_path / "ds"
    build_triplet(ds, INSIDE_PINS)
    ws = tmp_path / "ws"
    seen = []
    monkeypatch.setattr(segment, "SamSegmenter", FakeSegmenter)
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: seen.append(locks.read_pid(ws / locks.SERVER_LOCK)))
    assert server.main(["--no-browser", "--dataset", str(ds), "--workspace", str(ws),
                        "--export-dir", str(tmp_path / "out")]) == 0
    assert seen == [os.getpid()]
    assert not (ws / locks.SERVER_LOCK).exists()


def test_main_refuses_second_instance_and_keeps_lock(tmp_path, monkeypatch, capsys):
    import uvicorn

    import alat_anotasi.segment as segment
    from alat_anotasi import locks, server
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / locks.SERVER_LOCK).write_text("424242", encoding="ascii")
    monkeypatch.setattr(locks, "pid_alive", lambda pid: pid == 424242)
    monkeypatch.setattr(segment, "SamSegmenter", FakeSegmenter)
    called = []
    monkeypatch.setattr(server, "create_app", lambda *a, **k: called.append("app"))
    monkeypatch.setattr(uvicorn, "run", lambda *a, **k: called.append("run"))
    rc = server.main(["--no-browser", "--dataset", str(tmp_path / "ds"), "--workspace", str(ws),
                      "--export-dir", str(tmp_path / "out")])
    assert rc == 2
    assert called == []
    assert (ws / locks.SERVER_LOCK).read_text(encoding="ascii") == "424242"
    out = capsys.readouterr().out
    assert "Server sudah berjalan" in out and "http://127.0.0.1:8765" in out


def test_broken_state_file_does_not_break_list_or_get_overwritten(tmp_path):
    ds = tmp_path / "ds"
    build_triplet(ds, INSIDE_PINS)
    ws = tmp_path / "ws"
    store = Store(ws)
    c = TestClient(create_app(store, ds, FakeSegmenter, allowed_hosts=HOSTS))
    items = c.get("/api/items").json()
    assert len(items) == 1
    iid = items[0]["item_id"]
    p = ws / "items" / f"{iid:05d}.json"
    p.write_text('{"item_id": %d}' % iid, encoding="utf-8")
    before = p.read_bytes()
    # buat app baru: rescan() tidak boleh menimpa file yang ada tetapi bermasalah
    c2 = TestClient(create_app(Store(ws), ds, FakeSegmenter, allowed_hosts=HOSTS))
    assert p.read_bytes() == before
    assert c2.get("/api/items").status_code == 200
    assert c2.get("/api/items").json() == []
    b = c2.get("/api/broken").json()
    assert len(b) == 1 and b[0]["file"] == p.name
    assert c2.post("/api/process", json={}).status_code == 200
    assert p.read_bytes() == before
    r = c2.post("/api/export", json={"mode": "ulang"})
    assert r.status_code == 200 and r.json()["n_broken"] == 1
    assert not list((ws / "items").glob("*.corrupt"))


def _exported(tmp_path):
    c, store, ds = make(tmp_path)
    c = TestClient(create_app(store, ds, FakeSegmenter, export_dir=tmp_path / "out",
                              allowed_hosts=HOSTS))
    c.post("/api/items/4/status", json={"status": "selesai"})
    j = c.post("/api/export", json={"mode": "baru"}).json()
    return c, store, ds, j


def test_export_baru_marks_written_items(tmp_path):
    c, store, ds, j = _exported(tmp_path)
    assert j["n_images"] == 1 and j["n_marked"] == 1
    st = store.load(4)
    assert st.status == "sudah_diekspor"
    assert st.meta_export["folder"] == Path(j["path"]).name and "T" in st.meta_export["at"]
    j2 = c.post("/api/export", json={}).json()
    assert j2["n_images"] == 0 and j2["n_marked"] == 0


def test_export_default_mode_is_baru(tmp_path):
    c, store, ds = make(tmp_path)
    c = TestClient(create_app(store, ds, FakeSegmenter, export_dir=tmp_path / "out",
                              allowed_hosts=HOSTS))
    c.post("/api/items/4/status", json={"status": "selesai"})
    assert c.post("/api/export", json={}).json()["n_marked"] == 1


def test_export_ulang_includes_both_and_changes_nothing(tmp_path):
    c, store, ds, j = _exported(tmp_path)
    before = store.load(4)
    r = c.post("/api/export", json={"mode": "ulang"}).json()
    assert r["n_images"] == 1 and r["n_marked"] == 0
    assert store.load(4) == before


def test_export_legacy_only_done_mapping(tmp_path):
    c, store, ds, j = _exported(tmp_path)
    assert c.post("/api/export", json={"only_done": True}).json()["n_images"] == 0
    assert c.post("/api/export", json={"only_done": False}).json()["n_images"] == 1
    assert store.load(4).status == "sudah_diekspor"


def test_export_invalid_mode_rejected(tmp_path):
    c, store, ds, j = _exported(tmp_path)
    assert c.post("/api/export", json={"mode": "semua"}).status_code == 422


def test_export_does_not_mark_missing_photo(tmp_path):
    c, store, ds = make(tmp_path)
    c = TestClient(create_app(store, ds, FakeSegmenter, export_dir=tmp_path / "out",
                              allowed_hosts=HOSTS))
    c.post("/api/items/4/status", json={"status": "selesai"})
    st = store.load(4)
    st.photo = str(tmp_path / "hilang.jpg")
    store.save(st)
    j = c.post("/api/export", json={"mode": "baru"}).json()
    assert j["n_marked"] == 0 and store.load(4).status == "selesai"


def test_export_ignores_other_statuses(tmp_path):
    c, store, ds = make(tmp_path)
    c = TestClient(create_app(store, ds, FakeSegmenter, export_dir=tmp_path / "out",
                              allowed_hosts=HOSTS))
    j = c.post("/api/export", json={"mode": "ulang"}).json()
    assert j["n_images"] == 0 and j["n_marked"] == 0
    assert store.load(4).status != "sudah_diekspor"


def test_sudah_diekspor_blocks_mutations(tmp_path):
    c, store, ds, j = _exported(tmp_path)
    before = store.load(4)
    calls = [
        lambda: c.post("/api/items/4/annotations", json={"x": 5, "y": 5, "class_name": "Biji"}),
        lambda: c.post("/api/items/4/annotations/p1/point", json={"x": 5, "y": 5}),
        lambda: c.post("/api/items/4/annotations/p1/refine", json={"pos": [[1, 1]]}),
        lambda: c.patch("/api/items/4/annotations/p1", json={"class_name": "Biji"}),
        lambda: c.delete("/api/items/4/annotations/p1"),
        lambda: c.post("/api/items/4/align/manual", json={"pairs": true_pairs()}),
        lambda: c.post("/api/items/4/pair", json={"ref": "SCN-0004_ref.png"}),
        lambda: c.post("/api/items/4/status", json={"status": "belum_dicek"}),
        lambda: c.post("/api/items/4/status", json={"status": "sudah_diekspor"}),
    ]
    for call in calls:
        r = call()
        assert r.status_code == 400, r.text
    assert "diekspor" in c.delete("/api/items/4/annotations/p1").json()["detail"].lower()
    assert store.load(4) == before
    assert c.get("/api/items/4").status_code == 200


def test_cannot_set_sudah_diekspor_by_hand(tmp_path):
    c, store, ds = make(tmp_path)
    assert c.post("/api/items/4/status", json={"status": "sudah_diekspor"}).status_code == 400
    assert store.load(4).status != "sudah_diekspor"


def test_reopen_sudah_diekspor_to_selesai_keeps_meta_export(tmp_path):
    c, store, ds, j = _exported(tmp_path)
    meta = store.load(4).meta_export
    r = c.post("/api/items/4/status", json={"status": "selesai"})
    assert r.status_code == 200 and r.json()["status"] == "selesai"
    assert store.load(4).meta_export == meta
    assert c.post("/api/items/4/annotations/p1/point", json={"x": 9, "y": 9}).status_code == 200


def test_process_force_skips_sudah_diekspor(tmp_path):
    c, store, ds, j = _exported(tmp_path)
    before = store.load(4)
    c.post("/api/process", json={"force": True})
    wait_done(c)
    assert store.load(4) == before


def test_items_list_shows_sudah_diekspor(tmp_path):
    c, store, ds, j = _exported(tmp_path)
    assert c.get("/api/items").json()[0]["status"] == "sudah_diekspor"


def test_export_mark_failure_is_reported_not_fatal(tmp_path, monkeypatch):
    ds = tmp_path / "ds"
    build_triplet(ds, INSIDE_PINS, item_id=4)
    build_triplet(ds, INSIDE_PINS, item_id=5)
    store = Store(tmp_path / "ws")
    c = TestClient(create_app(store, ds, FakeSegmenter, export_dir=tmp_path / "out",
                              allowed_hosts=HOSTS))
    c.post("/api/process", json={})
    wait_done(c)
    for i in (4, 5):
        assert c.post(f"/api/items/{i}/status", json={"status": "selesai"}).status_code == 200
    real = store.save

    def flaky(st):
        if st.item_id == 5 and st.status == "sudah_diekspor":
            raise OSError("disk penuh")
        return real(st)

    monkeypatch.setattr(store, "save", flaky)
    r = c.post("/api/export", json={"mode": "baru"})
    assert r.status_code == 200
    j = r.json()
    assert j["path"] and j["n_marked"] == 1 and j["n_images"] == 2
    assert [f["item_id"] for f in j["mark_failed"]] == [5] and "disk penuh" in j["mark_failed"][0]["message"]
    report = (Path(j["path"]) / "export_report.txt").read_text(encoding="utf-8")
    assert "Gagal ditandai Sudah diekspor" in report and "5" in report
    assert store.load(4).status == "sudah_diekspor" and store.load(5).status == "selesai"


def test_export_ulang_not_blocked_by_batch_lock(tmp_path):
    from alat_anotasi import locks
    c, store, ds, j = _exported(tmp_path)
    (tmp_path / "ws" / locks.BATCH_LOCK).write_text(str(__import__("os").getpid()), encoding="ascii")
    assert c.post("/api/export", json={"mode": "ulang"}).status_code == 200
    assert c.post("/api/export", json={"mode": "baru"}).status_code == 409


def _json_path(ds):
    return ds / config.JSON_DIR / "SCN-0004_coords.json"


def test_json_added_later_unblocks_on_rescan(tmp_path):
    """Foto masuk tanpa JSON (pasangan bermasalah); JSON menyusul -> rescan memperbaiki pasangannya."""
    ds = tmp_path / "ds"
    build_triplet(ds, INSIDE_PINS)
    hidden = tmp_path / "json.bak"
    _json_path(ds).rename(hidden)
    store = Store(tmp_path / "ws")
    c = TestClient(create_app(store, ds, FakeSegmenter, allowed_hosts=HOSTS))
    st = c.get("/api/items/4").json()
    assert st["status"] == "pasangan_bermasalah" and "json_tidak_ada" in st["flags"]
    hidden.rename(_json_path(ds))
    r = c.post("/api/rescan").json()
    assert r["rescanned"] is True and r["n_updated"] == 1
    st = c.get("/api/items/4").json()
    assert st["status"] == "belum_diproses" and st["flags"] == []
    assert st["json"] == str(_json_path(ds)) and st["meta"]["uid"] == "SCN-0004"


def test_rescan_on_start_repairs_old_blocked_state(tmp_path):
    c, store, ds = make(tmp_path, process=False)
    st = store.load(4)
    st.json, st.status, st.flags, st.meta = None, "pasangan_bermasalah", ["json_tidak_ada"], {}
    store.save(st)
    c2 = TestClient(create_app(store, ds, FakeSegmenter, allowed_hosts=HOSTS))
    assert c2.get("/api/items/4").json()["status"] == "belum_diproses"


def test_rescan_keeps_worked_and_manual_states(tmp_path):
    c, store, ds = make(tmp_path)  # sudah diproses: punya anotasi
    _json_path(ds).unlink()
    assert c.post("/api/rescan").json()["n_updated"] == 0
    st = c.get("/api/items/4").json()
    assert st["status"] != "pasangan_bermasalah" and st["annotations"]
    # pasangan pilihan manual (uid_diabaikan) tidak dikembalikan ke pasangan otomatis
    st = store.load(4)
    st.annotations, st.status, st.flags = [], "belum_diproses", ["uid_diabaikan"]
    store.save(st)
    c.post("/api/rescan")
    assert store.load(4).flags == ["uid_diabaikan"]


def test_rescan_removes_untouched_item_whose_files_are_gone(tmp_path):
    c, store, ds = make(tmp_path, process=False)
    for d in (config.PHOTO_DIR, config.REF_DIR, config.JSON_DIR):
        for f in (ds / d).iterdir():
            f.unlink()
    r = c.post("/api/rescan").json()
    assert r["n_removed"] == 1 and store.load(4) is None
    assert c.get("/api/items").json() == []


def test_rescan_keeps_worked_item_whose_files_are_gone(tmp_path):
    c, store, ds = make(tmp_path)
    for d in (config.PHOTO_DIR, config.REF_DIR, config.JSON_DIR):
        for f in (ds / d).iterdir():
            f.unlink()
    assert c.post("/api/rescan").json()["n_removed"] == 0
    assert store.load(4) is not None


def test_rescan_skipped_while_batch_runs(tmp_path):
    c, store, ds = make(tmp_path, process=False)
    route = next(r for r in c.app.routes if getattr(r, "path", "") == "/api/process" and "GET" in r.methods)
    progress = next(cell.cell_contents for cell in route.endpoint.__closure__
                    if isinstance(cell.cell_contents, dict) and "running" in cell.cell_contents)
    progress["running"] = True
    try:
        assert c.post("/api/rescan").json()["rescanned"] is False
    finally:
        progress["running"] = False
