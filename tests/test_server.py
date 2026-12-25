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
    app = create_app(store, ds, FakeSegmenter)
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
    c2 = TestClient(create_app(store, ds, FakeSegmenter))
    assert len(store.load(4).annotations) == 3
    assert c2.get("/api/items").json()[0]["n_annotations"] == 3


def test_list_and_get(client):
    items = client.get("/api/items").json()
    assert len(items) == 1
    it = items[0]
    assert it["item_id"] == 4 and it["uid"] == "SCN-0004" and it["status"] == "belum_dicek"
    assert {"flags", "n_annotations", "n_flagged", "tray_group_id", "step_in_tray",
            "split", "inliers"} <= set(it)
    r = client.get("/api/items/4").json()
    assert len(r["annotations"]) == 3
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
    for bad in ("../x.png", "a/b.png", "a\\b.png", "tidak_ada.png"):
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


def test_mutation_persists_after_new_app(tmp_path):
    c, store, ds = make(tmp_path)
    c.post("/api/items/4/annotations/p1/point", json={"x": 1000, "y": 1000})
    c2 = TestClient(create_app(store, ds, FakeSegmenter))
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

    c = TestClient(create_app(store, ds, Slow))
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
                              export_dir=tmp_path / "out"))
    c.post("/api/process", json={})
    wait_done(c)
    c.post("/api/items/4/status", json={"status": "selesai"})
    r = c.post("/api/export", json={"only_done": True}).json()
    assert Path(r["path"]).parent == tmp_path / "out" and r["n_images"] == 1


@pytest.mark.slow
def test_e2e_script():
    import subprocess
    import sys
    r = subprocess.run([sys.executable, str(config.ROOT / "tools" / "e2e_check.py")],
                       capture_output=True, text=True, timeout=1800)
    assert r.returncode == 0, r.stdout + r.stderr
