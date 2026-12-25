# Alat Anotasi Titik → Polygon: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Aplikasi lokal yang mengubah titik cacat buatan rekan (JSON, dalam bingkai foto ref) menjadi polygon di foto dataset, menyediakan halaman review/koreksi di browser, lalu mengekspor COCO JSON per split untuk diunggah manual ke Roboflow.

**Architecture:** Paket Python `alat_anotasi` dengan modul terpisah untuk pairing, alignment (SIFT + homografi RANSAC), segmentasi (SAM berbasis prompt titik, CPU), penyimpanan status per foto (JSON di `workspace/`), pipeline batch, dan ekspor COCO. Backend FastAPI menyajikan API dan frontend statis (HTML + JS + canvas, tanpa build step). Semua logika diuji dengan pytest. Segmenter disuntikkan lewat protokol supaya tes tidak butuh model.

**Tech Stack:** Python 3.12 (venv), OpenCV (SIFT, findHomography), NumPy, Ultralytics SAM (MobileSAM bawaan), FastAPI + Uvicorn, pytest + httpx (TestClient), vanilla JS.

**Spec:** `D:\SKRIPSI\ALAT ANOTASI\docs\2026-12-25-alat-anotasi-titik-design.md`

## Global Constraints

- Root alat: `D:\SKRIPSI\ALAT ANOTASI\`. Kode di `alat_anotasi\`, tes di `tests\`, status kerja di `workspace\`, hasil ekspor di `export\`.
- Dataset sumber default `D:\SKRIPSI\DATASET\` dengan subfolder persis: `DATASET GAMBAR`, `DATASET REFERENSI TITIK GAMBAR`, `DATASET REFERENSI TITIK JSON`. **Tidak boleh ada file yang ditulis atau diubah di bawah folder dataset.**
- Berjalan di CPU (laptop i5-1135G7, RAM 12 GB, tanpa GPU NVIDIA). Internet hanya untuk instalasi dan unduh bobot model satu kali.
- Pakai venv `D:\SKRIPSI\ALAT ANOTASI\.venv`. Jangan memasang paket ke Python sistem (ada konflik numpy<2 dari tensorflow/mediapipe).
- Nama kelas = `class_name` dari JSON apa adanya. Daftar kelas dibentuk dari data, tidak di-hardcode.
- Hanya biji bertitik yang dianotasi.
- Bentuk anotasi polygon. Koordinat yang disimpan dan diekspor berada di bingkai **foto dataset**.
- Ekspor bawaan hanya foto berstatus `selesai`.
- Path mengandung spasi (mis. `DATASET GAMBAR`). Semua kode memakai `pathlib.Path`.
- Teks UI dalam Bahasa Indonesia.
- Status foto (string persis): `pasangan_bermasalah`, `belum_diproses`, `perlu_perhatian`, `belum_dicek`, `selesai`.
- Kode flag anotasi (string persis): `di_luar_foto`, `mask_kosong`, `mask_terlalu_kecil`, `mask_terlalu_besar`, `tumpang_tindih`.
- Kode flag foto: `penyelarasan_meragukan`, `uid_tidak_cocok`, `ref_tidak_ada`, `json_tidak_ada`, `foto_tidak_ada`.

## Review Focus

1. **Titik hasil pemetaan jatuh di luar foto** (pin dekat tepi ref): anotasi tetap dibuat dengan flag `di_luar_foto`, tanpa polygon, dan tidak crash. Tes: Task 4 `test_pin_outside_photo_flagged`.
2. **Dua titik pada biji yang sama/bersebelahan** menghasilkan mask tumpang-tindih: kedua anotasi diberi flag `tumpang_tindih`. Tes: Task 3 `test_overlap_flag`.
3. **Aplikasi ditutup/di-restart di tengah review:** semua edit sudah tersimpan, dan file status tidak pernah setengah tertulis. Tes: Task 4 `test_save_is_atomic_and_reloads`.
4. **JSON dari rekan ber-BOM atau field tambahan tak dikenal:** tetap terbaca. Tes: Task 1 `test_load_pinfile_with_bom_and_extra_keys`.
5. **Foto ref hilang atau penyelarasan gagal:** foto berstatus `perlu_perhatian`, dan penyelarasan manual dari ≥4 pasang titik memulihkannya. Tes: Task 2 `test_homography_from_pairs_*`, Task 6 `test_manual_align_endpoint`.

---

## File Structure

```
ALAT ANOTASI/
  .venv/                      (tidak di-commit)
  requirements.txt
  pytest.ini
  run.bat                     satu perintah: buka server + browser
  README.md                   cara pakai singkat (Bahasa Indonesia)
  alat_anotasi/
    __init__.py
    config.py                 path & ambang
    pairing.py                scan dataset → Triplet
    pinfile.py                baca JSON titik → PinFile
    align.py                  SIFT+RANSAC, homografi manual, pemetaan titik
    segment.py                Segmenter protocol, SamSegmenter, mask→polygon, flag
    store.py                  ItemState/Annotation + simpan/muat atomik
    pipeline.py               process_item(), resegment_annotation()
    batch.py                  CLI: python -m alat_anotasi.batch
    export.py                 ekspor COCO per split
    server.py                 FastAPI app
    static/index.html, app.js, style.css
  tests/
    conftest.py               fixture data sintetis + FakeSegmenter
    test_pairing.py test_align.py test_segment.py test_store.py
    test_pipeline.py test_export.py test_server.py
  workspace/                  status kerja (tidak di-commit)
  export/                     hasil ekspor (tidak di-commit)
```

---

### Task 1: Setup proyek, pairing, dan pembaca JSON titik

**Files:**
- Create: `requirements.txt`, `pytest.ini`, `.gitignore`, `alat_anotasi/__init__.py`, `alat_anotasi/config.py`, `alat_anotasi/pinfile.py`, `alat_anotasi/pairing.py`
- Test: `tests/test_pairing.py`, `tests/conftest.py`

**Interfaces:**
- Produces:
  - `config.DATASET_ROOT: Path` (default `D:\SKRIPSI\DATASET`, bisa ditimpa env `ALAT_DATASET_ROOT`), `config.WORKSPACE: Path`, `config.EXPORT_DIR: Path`, `config.PHOTO_DIR="DATASET GAMBAR"`, `config.REF_DIR="DATASET REFERENSI TITIK GAMBAR"`, `config.JSON_DIR="DATASET REFERENSI TITIK JSON"`.
  - `@dataclass Pin(index:int, class_name:str, code:str, x:float, y:float)` dengan x,y = `x_px`,`y_px` (bingkai ref).
  - `@dataclass PinFile(uid:str, meta:dict, ref_size:tuple[int,int], pins:list[Pin])`. `meta` berisi semua key top-level kecuali `pinpoints`.
  - `load_pinfile(path: Path) -> PinFile`
  - `extract_id(name: str) -> int | None`: angka pertama di nama file (`SCN_004.jpg`→4, `SCN-0004_ref.png`→4, `SCN-0004_coords.json`→4).
  - `@dataclass Triplet(item_id:int, photo:Path|None, ref:Path|None, json:Path|None, flags:list[str])`
  - `scan_dataset(root: Path) -> list[Triplet]`, terurut menurut `item_id`.

- [ ] **Step 1:** Buat venv dan pasang dependensi.
  `requirements.txt`: `ultralytics`, `opencv-python-headless`, `numpy`, `fastapi`, `uvicorn[standard]`, `pytest`, `httpx`.
  Run: `py -3.12 -m venv .venv && .venv\Scripts\python -m pip install -r requirements.txt`
  Expected: instalasi selesai, dan `.venv\Scripts\python -c "import cv2, ultralytics, fastapi"` tidak error.
- [ ] **Step 2:** `git init` di root alat. `.gitignore` berisi `.venv/`, `workspace/`, `export/`, `__pycache__/`, `*.pt`.
- [ ] **Step 3: Tulis tes gagal** di `tests/test_pairing.py`:

```python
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

def test_scan_dataset_pairs_and_flags(tmp_path):
    # buat folder dengan spasi seperti aslinya:
    # foto 4,5 ; ref 4 ; json 4 (uid SCN-0004), 5 (uid SCN-0449), 6
    trip = {t.item_id: t for t in scan_dataset(tmp_path)}
    assert trip[4].flags == []
    assert "uid_tidak_cocok" in trip[5].flags and "ref_tidak_ada" in trip[5].flags
    assert "foto_tidak_ada" in trip[6].flags
```

- [ ] **Step 4:** Run `.venv\Scripts\python -m pytest tests/test_pairing.py -v`. Expected: FAIL (modul belum ada).
- [ ] **Step 5:** Implementasikan `config.py`, `pinfile.py` (baca dengan `encoding="utf-8-sig"`), dan `pairing.py` sesuai Interfaces. Flag `uid_tidak_cocok` diberikan jika `extract_id(uid) != item_id`.
- [ ] **Step 6:** Run tes yang sama. Expected: PASS. Lalu `pytest` dengan data asli: `scan_dataset(Path(r"D:\SKRIPSI\DATASET"))` mengembalikan id 4, 167, 532, 612 tanpa flag (tes `test_real_dataset_tray003`, di-skip jika folder tidak ada).
- [ ] **Step 7:** Commit `feat: pairing dan pembaca JSON titik`.

---

### Task 2: Penyelarasan ref → foto

**Files:**
- Create: `alat_anotasi/align.py`
- Test: `tests/test_align.py`

**Interfaces:**
- Consumes: `PinFile`, `Pin` (Task 1).
- Produces:
  - `@dataclass AlignResult(H: list[list[float]] | None, n_good:int, n_inliers:int, ok:bool, reason:str, method:str)` dengan `method ∈ {"auto","manual"}`.
  - `align_images(ref_path: Path, photo_path: Path, pins: list[Pin]) -> AlignResult`
  - `homography_from_pairs(pairs: list[tuple[float,float,float,float]]) -> AlignResult` dengan pasangan `(ref_x, ref_y, photo_x, photo_y)`. Minimal 4 pasang. Jika kurang, `ok=False, reason="minimal 4 pasang titik"`.
  - `map_points(H, pts: list[tuple[float,float]]) -> list[tuple[float,float]]`
  - `is_plausible(H) -> tuple[bool, str]`
  - Konstanta di `config.py`: `MIN_INLIERS = 15`, `SCALE_RANGE = (0.5, 3.0)`.

Algoritma `align_images` (dari prototipe yang sudah diverifikasi pengguna):
1. Grayscale + `cv2.createCLAHE(3.0, (8,8))`.
2. Mask ref: nolkan 7% tinggi terbawah (legenda), kotak tengah-atas `x∈[0.4w,0.6w], y<0.045h` (label "ATAS"), dan lingkaran radius 16 px di tiap pin.
3. `cv2.SIFT_create(8000)`, FLANN (`algorithm=1, trees=5`, `checks=64`), ratio test 0.75.
4. `cv2.findHomography(..., cv2.RANSAC, 4.0)`.
5. `ok = n_inliers >= MIN_INLIERS and is_plausible(H)[0]`.

`is_plausible`: determinan bagian 2×2 > 0, dan skala tiap sumbu (norma kolom 2×2) berada di `SCALE_RANGE`. Rotasi apa pun diperbolehkan.

- [ ] **Step 1: Tulis tes gagal**:

```python
def test_recovers_synthetic_homography(tmp_path):
    # tekstur acak 1408² (blob mirip biji), warp dengan H_true (skala 1.33/1.48, translasi -8,12) ke 1728²
    res = align_images(ref, photo, pins=[])
    assert res.ok and res.n_inliers >= 15
    assert max_point_error(res.H, H_true, grid_pts) < 3.0

def test_recovers_rotated_90(tmp_path):
    # sama, tetapi foto diputar 90°
    assert align_images(ref, photo_rot, pins=[]).ok

def test_implausible_flip_rejected():
    ok, reason = is_plausible([[-1,0,0],[0,1,0],[0,0,1]])
    assert not ok

def test_homography_from_pairs_exact():
    pairs = [(0,0,10,10),(100,0,143,10),(0,100,10,158),(100,100,143,158)]
    res = homography_from_pairs(pairs)
    assert res.ok and res.method == "manual"
    assert map_points(res.H, [(50,50)])[0] == pytest.approx((76.5, 84.0), abs=0.5)

def test_homography_from_pairs_too_few():
    assert not homography_from_pairs([(0,0,1,1)]*3).ok

@pytest.mark.skipif(not REAL.exists(), reason="data asli tidak ada")
def test_real_scn0004_hull_pin_lands_on_hull():
    pf = load_pinfile(REAL_JSON)
    res = align_images(REAL_REF, REAL_PHOTO, pf.pins)
    assert res.ok and res.n_inliers >= 25
    hl = next(p for p in pf.pins if p.code == "HL" and p.y < 200)
    x, y = map_points(res.H, [(hl.x, hl.y)])[0]
    assert abs(x - 137) < 25 and abs(y - 133) < 25   # biji hull cokelat kiri atas (diverifikasi pengguna)
```

- [ ] **Step 2:** Run `pytest tests/test_align.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implementasikan `align.py` sesuai algoritma di atas.
- [ ] **Step 4:** Run tes. Expected: PASS. Tes data asli harus PASS untuk keempat foto TRAY-003 (parametrize id 4/167/532/612 dengan `res.ok`).
- [ ] **Step 5:** Commit `feat: penyelarasan ref ke foto`.

---

### Task 3: Segmentasi titik → polygon

**Files:**
- Create: `alat_anotasi/segment.py`, `tools/bench_sam.py`
- Test: `tests/test_segment.py`, `tests/conftest.py` (tambah `FakeSegmenter`)

**Interfaces:**
- Produces:
  - `class Segmenter(Protocol)`: `set_image(path: Path) -> None`; `segment(pos: list[tuple[float,float]], neg: list[tuple[float,float]]) -> np.ndarray` (mask bool HxW dari gambar yang sedang di-set).
  - `class SamSegmenter(Segmenter)`: `__init__(model: str = config.SAM_MODEL)`, dengan `config.SAM_MODEL = "mobile_sam.pt"`. Memakai `ultralytics.models.sam.Predictor` (`set_image` sekali per foto, lalu `predictor(points=..., labels=...)`). `set_image` pada path yang sama tidak menghitung ulang.
  - `mask_to_polygon(mask: np.ndarray, point: tuple[float,float]) -> list[float] | None`: komponen terhubung yang memuat `point` (atau yang terdekat dalam 10 px), kontur luar, `cv2.approxPolyDP` epsilon `0.01 × keliling`, minimal 3 titik. Kembalikan `[x1,y1,x2,y2,...]`, atau `None` jika mask kosong.
  - `polygon_area(poly: list[float]) -> float`, `polygon_bbox(poly) -> list[float]` (`[x,y,w,h]`).
  - `flag_annotations(polys: dict[str, list[float] | None]) -> dict[str, list[str]]`: per id anotasi.
    - `mask_kosong` jika `None`.
    - `mask_terlalu_kecil` / `mask_terlalu_besar` jika luas < 0.25× atau > 4× median luas polygon non-None di foto itu (hanya jika ≥3 polygon).
    - `tumpang_tindih` jika IoU (rasterisasi polygon) dengan polygon lain > 0.3.
  - `FakeSegmenter` (tes): `segment` mengembalikan mask lingkaran radius 20 px di titik positif pertama.

- [ ] **Step 1: Tulis tes gagal**:

```python
def test_mask_to_polygon_picks_component_under_point():
    mask = two_disks(centers=[(50,50),(150,50)], r=20, shape=(100,200))
    poly = mask_to_polygon(mask, (150, 50))
    assert 130 < polygon_bbox(poly)[0] < 135

def test_empty_mask_returns_none():
    assert mask_to_polygon(np.zeros((50,50), bool), (10,10)) is None

def test_size_flags():
    polys = {"a": disk_poly(20), "b": disk_poly(20), "c": disk_poly(20), "d": disk_poly(60), "e": disk_poly(5)}
    f = flag_annotations(polys)
    assert "mask_terlalu_besar" in f["d"] and "mask_terlalu_kecil" in f["e"] and f["a"] == []

def test_overlap_flag():
    f = flag_annotations({"a": disk_poly(20, c=(100,100)), "b": disk_poly(20, c=(105,100))})
    assert "tumpang_tindih" in f["a"] and "tumpang_tindih" in f["b"]

@pytest.mark.slow
def test_sam_on_real_photo_returns_bean_sized_mask():
    s = SamSegmenter(); s.set_image(REAL_PHOTO)
    poly = mask_to_polygon(s.segment([(137,133)], []), (137,133))
    assert 600 < polygon_area(poly) < 6000   # biji ±40 px
```

- [ ] **Step 2:** Run `pytest tests/test_segment.py -v -m "not slow"`. Expected: FAIL.
- [ ] **Step 3:** Implementasikan `segment.py` sesuai Interfaces.
- [ ] **Step 4:** Run tes non-slow. Expected: PASS. Run `pytest -m slow`. Expected: PASS (unduh bobot sekali).
- [ ] **Step 5:** Buat `tools/bench_sam.py --photo <path> --json <path> --ref <path> --model <nama>`. Script ini menyelaraskan, menyegmentasi semua pin, mencetak `set_image` (detik), rata-rata `segment` per titik (ms), dan jumlah flag, lalu menyimpan overlay PNG ke `workspace/bench/`. Jalankan untuk `mobile_sam.pt` dan `sam2.1_t.pt` pada SCN-0004 dan SCN-0612. Pilih yang flag-nya lebih sedikit dan overlay-nya rapi. Jika rata-rata segment > 1500 ms per titik, pilih yang lebih cepat. Tulis hasil dan pilihan di README, dan set `config.SAM_MODEL`.
- [ ] **Step 6:** Commit `feat: segmentasi titik ke polygon`.

---

### Task 4: Penyimpanan status dan pipeline per foto

**Files:**
- Create: `alat_anotasi/store.py`, `alat_anotasi/pipeline.py`, `alat_anotasi/batch.py`
- Test: `tests/test_store.py`, `tests/test_pipeline.py`

**Interfaces:**
- Consumes: `Triplet`, `scan_dataset` (T1), `AlignResult`, `align_images`, `map_points` (T2), `Segmenter`, `mask_to_polygon`, `flag_annotations` (T3).
- Produces:
  - `@dataclass Annotation(aid:str, class_name:str, code:str, point:list[float], pos_extra:list[list[float]], neg_extra:list[list[float]], polygon:list[float]|None, flags:list[str], source:str)`. `source ∈ {"pin","manual"}`. `aid` = `"p<index>"` untuk pin, `"m<n>"` untuk manual.
  - `@dataclass ItemState(item_id:int, photo:str|None, ref:str|None, json:str|None, meta:dict, photo_size:list[int]|None, align:dict|None, annotations:list[Annotation], status:str, flags:list[str], updated_at:str)`
  - `class Store`: `__init__(root: Path)`; `load(item_id) -> ItemState | None`; `save(state) -> None` (tulis ke `.tmp` lalu `os.replace`); `all() -> list[ItemState]`. File: `workspace/items/<item_id:05d>.json`.
  - `init_state(t: Triplet) -> ItemState`: status `pasangan_bermasalah` jika flag foto ada, selain itu `belum_diproses`.
  - `process_item(state, segmenter, align_result: AlignResult | None = None, force: bool = False) -> ItemState`: jika `align_result` None, jalankan `align_images`. Jika `not ok`, status `perlu_perhatian` + flag `penyelarasan_meragukan`, anotasi tetap dibuat dari H bila ada. Petakan pin, segmentasi, isi polygon dan flag. Titik di luar `[0,w)×[0,h)` mendapat flag `di_luar_foto` tanpa polygon dan tanpa memanggil segmenter. Status akhir: `perlu_perhatian` jika ada flag foto atau anotasi, selain itu `belum_dicek`. Status `selesai` tidak pernah ditimpa kecuali dipanggil dengan `force=True`.
  - `resegment(state, aid, segmenter) -> ItemState`: segmentasi ulang satu anotasi dari `point` + `pos_extra`/`neg_extra`, lalu hitung ulang flag seluruh foto.
  - CLI `python -m alat_anotasi.batch [--ids 4 167] [--force]`: scan, init state yang belum ada, proses yang `belum_diproses` (atau semua dengan `--force`, kecuali `selesai`), cetak progres `[i/n] SCN-xxxx: N anotasi, status`.

- [ ] **Step 1: Tulis tes gagal**:

```python
def test_save_is_atomic_and_reloads(tmp_path):
    st = Store(tmp_path); s = sample_state(); st.save(s)
    assert st.load(s.item_id) == s
    assert not list((tmp_path/"items").glob("*.tmp"))

def test_process_item_with_fake_segmenter(synthetic_triplet):
    s = process_item(init_state(synthetic_triplet), FakeSegmenter())
    assert s.status == "belum_dicek" and len(s.annotations) == 3
    assert all(a.polygon for a in s.annotations)

def test_pin_outside_photo_flagged(synthetic_triplet_with_edge_pin):
    s = process_item(init_state(synthetic_triplet_with_edge_pin), FakeSegmenter())
    a = next(a for a in s.annotations if "di_luar_foto" in a.flags)
    assert a.polygon is None and s.status == "perlu_perhatian"

def test_failed_alignment_marks_attention(triplet_with_blank_ref):
    s = process_item(init_state(triplet_with_blank_ref), FakeSegmenter())
    assert s.status == "perlu_perhatian" and "penyelarasan_meragukan" in s.flags

def test_selesai_not_overwritten(synthetic_triplet):
    s = init_state(synthetic_triplet); s.status = "selesai"
    assert process_item(s, FakeSegmenter()).status == "selesai"

def test_resegment_uses_moved_point(...):
    # geser point anotasi p1 ke lokasi baru → bbox polygon ikut berpindah
```

- [ ] **Step 2:** Run `pytest tests/test_store.py tests/test_pipeline.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implementasikan `store.py`, `pipeline.py`, `batch.py`.
- [ ] **Step 4:** Run tes. Expected: PASS.
- [ ] **Step 5:** Run `python -m alat_anotasi.batch` pada data asli. Expected: 4 foto TRAY-003 berstatus `belum_dicek` atau `perlu_perhatian`, dengan jumlah anotasi 31/53/95/108. Catat waktu total di README.
- [ ] **Step 6:** Commit `feat: store dan pipeline batch`.

---

### Task 5: Ekspor COCO per split

**Files:**
- Create: `alat_anotasi/export.py`
- Test: `tests/test_export.py`

**Interfaces:**
- Consumes: `Store`, `ItemState` (T4), `polygon_bbox`, `polygon_area` (T3).
- Produces: `export_coco(store: Store, out_root: Path, only_done: bool = True) -> Path`.
  - Membuat `out_root/<YYYYmmdd-HHMMSS>/{train,valid,test}/`, menyalin foto (nama file asli), dan menulis `_annotations.coco.json` di tiap split yang berisi foto.
  - Pemetaan split dari `meta["rekomendasi_split"]` (case-insensitive): `train`→train, `valid`/`validation`/`val`→valid, `test`→test. Lainnya → train, ditambah peringatan di `export_report.txt`.
  - `categories`: semua `class_name` dari anotasi yang diekspor (di semua split), terurut alfabet, `id` mulai 1, sama di semua split.
  - Anotasi tanpa polygon dilewati dan dicatat di report.
  - Field COCO: `images[{id,file_name,width,height}]`, `annotations[{id,image_id,category_id,segmentation:[poly],bbox,area,iscrowd:0}]`.

- [ ] **Step 1: Tulis tes gagal**:

```python
def test_only_done_exported(store_with_two_items):     # satu selesai, satu belum_dicek
    out = export_coco(store, tmp_path)
    coco = json.loads((out/"train"/"_annotations.coco.json").read_text())
    assert len(coco["images"]) == 1

def test_split_mapping_and_shared_categories(store_mixed_splits):
    out = export_coco(store, tmp_path, only_done=False)
    assert (out/"valid"/"_annotations.coco.json").exists()
    cats = [json.loads((out/s/"_annotations.coco.json").read_text())["categories"] for s in ("train","valid")]
    assert cats[0] == cats[1]

def test_bbox_area_from_polygon_in_photo_frame(store_one_square):   # polygon persegi 10..50
    ann = load_coco(out)["annotations"][0]
    assert ann["bbox"] == [10,10,40,40] and ann["area"] == 1600

def test_annotation_without_polygon_skipped_and_reported(...)
```

- [ ] **Step 2:** Run `pytest tests/test_export.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implementasikan `export.py`.
- [ ] **Step 4:** Run tes. Expected: PASS.
- [ ] **Step 5:** Commit `feat: ekspor COCO per split`.

---

### Task 6: API server

**Files:**
- Create: `alat_anotasi/server.py`
- Test: `tests/test_server.py`

**Interfaces:**
- Consumes: semua modul sebelumnya.
- Produces: `create_app(store: Store, dataset_root: Path, segmenter_factory: Callable[[], Segmenter]) -> FastAPI`. Segmenter dibuat malas (saat pertama dibutuhkan) dan dipakai bersama. Satu `threading.Lock` membungkus semua pemanggilan segmenter.

Endpoint (JSON; `{id}` = item_id):

| Method | Path | Body | Hasil |
|---|---|---|---|
| GET | `/` | – | `static/index.html` |
| GET | `/api/items` | – | `[{item_id, uid, status, flags, n_annotations, n_flagged, tray_group_id, step_in_tray, split, inliers}]` |
| GET | `/api/items/{id}` | – | `ItemState` lengkap + `classes` (semua class_name/code yang dikenal dari seluruh JSON) |
| GET | `/api/items/{id}/photo`, `/ref` | – | file gambar |
| POST | `/api/items/{id}/annotations/{aid}/point` | `{x,y}` | set `point`, kosongkan extra, resegment → state |
| POST | `/api/items/{id}/annotations/{aid}/refine` | `{pos:[[x,y]], neg:[[x,y]]}` | tambah extra, resegment → state |
| PATCH | `/api/items/{id}/annotations/{aid}` | `{class_name}` atau `{polygon}` | ubah kelas/polygon (code ikut dari daftar kelas) → state |
| DELETE | `/api/items/{id}/annotations/{aid}` | – | hapus → state |
| POST | `/api/items/{id}/annotations` | `{x,y,class_name}` | anotasi manual baru (`source="manual"`) + segmentasi → state |
| POST | `/api/items/{id}/align/manual` | `{pairs:[[rx,ry,px,py],...]}` | `homography_from_pairs` → `process_item(force=True)` → state, atau 400 dengan `reason` |
| POST | `/api/items/{id}/pair` | `{photo?, ref?, json?}` (nama file di folder masing-masing) | pasangkan ulang, init ulang → state |
| POST | `/api/items/{id}/status` | `{status}` | hanya `selesai`/`belum_dicek` yang diizinkan → state |
| POST | `/api/process` | `{ids?: [int], force?: bool}` | jalankan batch di thread latar → `{started:true}` |
| GET | `/api/process` | – | `{running, done, total, current}` |
| POST | `/api/export` | `{only_done: bool}` | `{path, n_images, n_annotations}` |

Setiap mutasi langsung `store.save()` (simpan otomatis).

- [ ] **Step 1: Tulis tes gagal** dengan `TestClient` + `FakeSegmenter` + dataset sintetis:

```python
def test_list_and_get(client): ...
def test_move_point_resegments(client):     # bbox polygon berpindah mengikuti x,y baru
def test_add_delete_change_class(client):
def test_manual_align_endpoint(client_blank_ref):
    r = client.post("/api/items/1/align/manual", json={"pairs": four_true_pairs})
    assert r.status_code == 200 and r.json()["align"]["method"] == "manual"
    r = client.post("/api/items/1/align/manual", json={"pairs": four_true_pairs[:3]})
    assert r.status_code == 400
def test_status_only_allowed_values(client):  # "pasangan_bermasalah" → 400
def test_export_endpoint(client):
def test_mutation_persists_after_new_app(client, store):   # buat app baru dari store yang sama → edit masih ada
```

- [ ] **Step 2:** Run `pytest tests/test_server.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implementasikan `server.py`.
- [ ] **Step 4:** Run seluruh tes `pytest -m "not slow"`. Expected: PASS semua.
- [ ] **Step 5:** Commit `feat: API server`.

---

### Task 7: Antarmuka review (frontend statis)

**Files:**
- Create: `alat_anotasi/static/index.html`, `app.js`, `style.css`
- Test: `tests/test_server.py::test_index_served` (smoke). Sisanya diverifikasi manual di browser.

**Interfaces:**
- Consumes: endpoint Task 6.

Perilaku yang harus ada (spec §5.4):
- **Halaman daftar:** tabel foto (ID, tray + step, split, jumlah anotasi, jumlah flag, inlier, status berwarna) dengan filter status dan pengelompokan per tray. Tombol "Proses semua yang belum" (POST `/api/process`, tampilkan progres dari GET `/api/process` tiap 2 detik) dan "Ekspor" (pilihan hanya selesai / semua; tampilkan path hasil).
- **Editor:** canvas foto dengan zoom (roda mouse, berpusat di kursor) dan pan (drag tombol tengah atau spasi+drag). Polygon semi-transparan berwarna per kelas, kode kelas sebagai label, dan anotasi ber-flag diberi garis putus-putus merah.
- Panel kanan: daftar anotasi (kode, kelas, flag; klik untuk memilih dan memusatkan), metadata (grade, placed/target, split, inlier, flag foto), dan dropdown kelas untuk anotasi terpilih.
- Interaksi:
  - klik anotasi untuk memilih;
  - drag titik anotasi terpilih → POST `.../point` saat dilepas;
  - Shift+klik → refine positif; Alt+klik → refine negatif;
  - tombol `N` lalu klik → anotasi baru dengan kelas yang dipilih di dropdown;
  - `Delete` → hapus;
  - tombol "Edit polygon": simpul bisa di-drag, lalu PATCH saat selesai.
- Toggle `R`: tampilkan foto ref di panel berdampingan dengan titik JSON asli. Mode "Selaraskan manual": klik bergantian ref ↔ foto untuk membuat pasangan (bernomor), lalu tombol "Hitung" → POST `.../align/manual`. Pesan 400 ditampilkan apa adanya.
- Pemilih pasangan ulang (dropdown nama file) hanya muncul untuk status `pasangan_bermasalah`.
- `Enter` → tandai selesai dan buka foto berikutnya yang belum selesai. `←`/`→` → foto sebelumnya/berikutnya.
- Semua teks Bahasa Indonesia. Bilah bantuan pintasan di bawah canvas.

- [ ] **Step 1:** Tulis tes smoke `test_index_served`: GET `/` → 200 dan memuat `<canvas`. Run, Expected: FAIL.
- [ ] **Step 2:** Implementasikan ketiga file statis.
- [ ] **Step 3:** Run tes. Expected: PASS.
- [ ] **Step 4: Verifikasi manual** pada data asli (jalankan server, buka di browser). Checklist:
  - daftar 4 foto TRAY-003 tampil;
  - SCN-0004 terbuka dengan 31 polygon;
  - zoom/pan lancar;
  - menggeser satu titik membuat polygon baru (< 2 dtk setelah `set_image` pertama);
  - ubah kelas, hapus, tambah, dan refine berfungsi;
  - toggle ref berfungsi;
  - Enter menandai selesai;
  - reload halaman: perubahan masih ada.
- [ ] **Step 5:** Commit `feat: antarmuka review`.

---

### Task 8: Peluncur, README, dan uji ujung-ke-ujung

**Files:**
- Create: `run.bat`, `README.md`
- Modify: `alat_anotasi/server.py` (blok `__main__`: argumen `--dataset`, `--port 8765`, buka browser otomatis)

- [ ] **Step 1:** `run.bat` mengaktifkan `.venv`, lalu menjalankan `python -m alat_anotasi.server --port 8765`, yang membuka `http://127.0.0.1:8765` di browser.
- [ ] **Step 2:** `README.md` (Bahasa Indonesia) berisi:
  - instalasi (Task 1 Step 1);
  - menaruh data di `D:\SKRIPSI\DATASET\` dengan tiga subfolder;
  - `run.bat`;
  - alur kerja: proses → review → Enter selesai → ekspor;
  - daftar pintasan;
  - cara unggah ke Roboflow (unggah folder `export\<waktu>\train` dll. beserta `_annotations.coco.json`);
  - hasil benchmark SAM dari Task 3.
- [ ] **Step 3: Uji ujung-ke-ujung:**
  - hapus `workspace/`, jalankan `run.bat`, proses semua, review dan tandai selesai SCN-0004, lalu ekspor;
  - cek `export/<waktu>/train/_annotations.coco.json` berisi 1 image, 31 anotasi, dan kategori sesuai class_name JSON;
  - pastikan isi `D:\SKRIPSI\DATASET\` tidak berubah (bandingkan daftar file + mtime sebelum/sesudah).
- [ ] **Step 4:** Run seluruh tes `pytest`. Expected: PASS semua (termasuk slow).
- [ ] **Step 5:** Commit `docs: README dan peluncur`.
