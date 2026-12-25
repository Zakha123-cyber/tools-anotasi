# Alat Anotasi Titik

## Ringkasan

Alat lokal (berjalan di laptop, tanpa GPU) untuk membuat anotasi polygon biji kopi cacat dari foto dataset.
Tiap foto punya gambar referensi dan JSON titik (pin) yang sudah menandai biji bercacat beserta kelasnya.
Alat ini memasangkan ketiga file berdasarkan nomor, menyelaraskan gambar referensi ke foto (SIFT + RANSAC),
memindahkan tiap pin ke foto, lalu meminta SAM (`mobile_sam.pt`) membuat mask dan polygon per biji.
Anda tinggal mereview di browser, memperbaiki bila perlu, menandai selesai, lalu mengekspor format COCO
untuk diunggah ke Roboflow. Dataset sumber tidak pernah diubah.

## Instalasi

Perlu Python 3.12 dan internet (hanya untuk instalasi dan unduh bobot satu kali). Di folder alat ini:

```
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```

Jangan memasang paket ke Python sistem. Pada proses pertama, bobot `mobile_sam.pt` diunduh otomatis ke `models/`.

## Struktur data yang dibutuhkan

Secara bawaan dataset ada di `D:\SKRIPSI\DATASET\` (ubah dengan `--dataset` atau variabel lingkungan `ALAT_DATASET_ROOT`)
dengan tiga subfolder persis:

```
DATASET GAMBAR\                  SCN_004.jpg   SCN_167.jpg ...
DATASET REFERENSI TITIK GAMBAR\  SCN-0004_ref.png   SCN-0167_ref.png ...
DATASET REFERENSI TITIK JSON\    SCN-0004_coords.json   SCN-0167_coords.json ...
```

Pasangan dibentuk dari **angka pertama pada nama file** (`SCN_004.jpg`, `SCN-0004_ref.png`, `SCN-0004_coords.json`
semuanya nomor 4). Bila salah satu file hilang atau `uid` di JSON tidak cocok, foto berstatus
`pasangan_bermasalah` (lihat "Pasangan ulang").

Field JSON yang dipakai: `uid`, `resolution` (`width`, `height`), `pinpoints[]` (`index`, `class_name`, `code`, `x_px`, `y_px`),
serta metadata `tray_group_id`, `step_in_tray`, `rekomendasi_split` (Train/Valid/Test) dan lainnya yang ditampilkan sebagai info foto.
Nama kelas diambil dari `class_name` apa adanya; daftar kelas dibentuk dari data.

## Menjalankan

Klik dua kali `run.bat` (boleh dari Explorer). Server berjalan di `http://127.0.0.1:8765` dan browser terbuka otomatis.
Tutup jendela hitamnya untuk berhenti.

Atau lewat terminal:

```
.venv\Scripts\python -m alat_anotasi.server [--dataset PATH] [--workspace PATH] [--export-dir PATH] [--port 8765] [--no-browser]
```

- `--dataset`: folder dataset (bawaan `D:\SKRIPSI\DATASET`)
- `--workspace`: tempat status kerja (bawaan `workspace/`)
- `--export-dir`: tempat hasil ekspor (bawaan `export/`)
- `--port`: bawaan 8765; server hanya mengikat 127.0.0.1
- `--no-browser`: jangan buka browser otomatis

## Alur kerja

1. **Proses**: di halaman daftar klik "Proses semua yang belum" (sekitar 10-15 detik per foto di CPU; model dimuat saat pertama dipakai).
2. **Review**: klik sebuah foto, periksa polygon, perbaiki yang salah (lihat pintasan).
3. **Enter**: menandai foto `selesai` dan membuka foto berikutnya yang perlu dicek.
4. **Ekspor**: tombol "Ekspor" di halaman daftar (bawaan hanya foto `selesai`).

Arti status:

| Status | Arti |
|---|---|
| `pasangan_bermasalah` | file foto/ref/JSON hilang atau tidak cocok; pilih ulang pasangan |
| `belum_diproses` | belum dijalankan penyelarasan + SAM |
| `perlu_perhatian` | ada anotasi ber-flag (mis. mask kosong/terlalu kecil/besar, di luar foto, tumpang tindih) atau penyelarasan meragukan |
| `belum_dicek` | sudah diproses, tidak ada flag, belum Anda tandai |
| `selesai` | sudah Anda setujui; ikut diekspor |

## Pintasan keyboard dan mouse

| Aksi | Fungsi |
|---|---|
| Roda | zoom |
| Tengah / Spasi+seret | geser |
| Klik | pilih |
| Seret titik | pindah titik |
| Shift+klik | tambah area |
| Alt+klik | kurangi area |
| N lalu klik | anotasi baru |
| Delete | hapus |
| R | ref |
| F | pas layar |
| Enter | selesai & berikutnya |
| ← / → | foto lain |
| Esc | batal |

Shift+klik dan Alt+klik dipakai pada anotasi yang sedang terpilih (menambah atau mengurangi area mask).
"Edit polygon" menggeser simpul polygon; Enter menyimpan, Esc membatalkan.

## Penyelarasan manual dan Pasangan ulang

**Selaraskan manual**: pakai bila penyelarasan otomatis meragukan (flag `penyelarasan_meragukan`, inlier sedikit)
atau polygon bergeser dari biji. Klik tombol "Selaraskan manual", lalu klik titik yang sama bergantian di ref dan di foto
(minimal 4 pasang, tersebar), tekan "Hitung (Enter)". Semua anotasi foto itu dibangun ulang.

**Pasangan ulang**: untuk foto `pasangan_bermasalah`, pilih file foto, ref, dan JSON yang benar dari tiga daftar di panel
kanan, lalu "Simpan pasangan". Foto kembali `belum_diproses` dan perlu diproses.

## Ekspor dan unggah ke Roboflow

Ekspor menulis ke `export/<waktu>/`:

```
export/20261225-143210/
  train/  _annotations.coco.json  + gambar
  valid/  _annotations.coco.json  + gambar
  test/   _annotations.coco.json  + gambar
```

Pembagian mengikuti `rekomendasi_split` pada JSON. Koordinat berada di bingkai foto dataset.
Di Roboflow: buat proyek, **Upload**, lalu pilih folder split (mis. `train`) beserta isinya; anotasi dibaca dari
`_annotations.coco.json`. Anotasinya polygon, sehingga bisa dipakai juga untuk deteksi objek (kotak diturunkan dari polygon).

## Benchmark SAM

CPU i5-1135G7, tanpa GPU. Satu titik positif per biji, semua pin SCN-0004 (31 pin) dan SCN-0612 (108 pin).
Skrip: `python tools/bench_sam.py --photo ... --json ... --ref ... --model <nama>`; overlay di `workspace/bench/`.

| Model | set_image | segment rata-rata | Flag SCN-0004 | Flag SCN-0612 |
|---|---|---|---|---|
| mobile_sam.pt | 1.36 s | 99 ms/titik | 0 | 0 |
| sam2.1_t.pt | 2.17 s (30 s pada panggilan pertama, pemanasan) | 103 ms/titik (SCN-0004), 97 ms (SCN-0612) | 0 | 0 |

Kedua model menghasilkan polygon rapi; flag sama (nol). Dipilih **mobile_sam.pt** (`config.SAM_MODEL`):
lebih kecil, set_image lebih cepat, kualitas setara. Bobot disimpan di `models/` (tidak di-commit).

## Batch awal

`python -m alat_anotasi.batch [--ids 4 167] [--force]` memproses foto `belum_diproses` dan menyimpan status ke `workspace/items/`.
Data asli TRAY-003 (4 foto, 287 anotasi, SAM mobile_sam.pt, CPU): 46 s total termasuk penyelarasan
(31, 53, 95, 108 anotasi; 3 foto `belum_dicek`, SCN-0612 `perlu_perhatian` karena 1 `mask_terlalu_kecil`).

## Batch lewat terminal

`python -m alat_anotasi.batch [--ids 4 167] [--force]` memproses foto `belum_diproses` tanpa membuka browser.
Bila satu foto gagal, dicetak `[i/n] SCN-xxxx: GAGAL — <pesan>`, foto lain tetap diproses, dan kode keluar tidak nol.

## Catatan dan keterbatasan

- Memproses ulang (`--force` atau "Selaraskan manual") membangun ulang anotasi foto itu dan menimpa koreksi manualnya.
  Foto berstatus `selesai` tidak ikut diproses ulang.
- Hanya biji yang bertitik (pin) yang dianotasi; biji lain di foto diabaikan.
- Berjalan di CPU: pemuatan foto untuk SAM sekitar 1-2 detik, tiap segmentasi sekitar 0,1 detik (lihat benchmark).
- Uji ujung-ke-ujung dengan data asli: `python tools/e2e_check.py` (memakai workspace dan folder ekspor sementara).

