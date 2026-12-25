# Alat Anotasi Titik

(Cara pakai lengkap akan ditambahkan di Task 8.)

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
