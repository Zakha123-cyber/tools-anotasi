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
.venv\Scripts\python -m pip install -r requirements.lock.txt
```

`requirements.lock.txt` mengunci versi persis yang sudah diuji (hasil `pip freeze` venv kerja), supaya hasil
penyelarasan dan segmentasi untuk skripsi bisa diulang. `requirements.txt` hanya daftar paket longgar; pakai bila
ingin versi terbaru (`pip install -r requirements.txt`). OpenCV datang dari `opencv-python` yang dibawa ultralytics.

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
semuanya nomor 4). Bila foto atau JSON hilang, JSON rusak, atau `uid` di JSON tidak cocok, foto berstatus
`pasangan_bermasalah` (lihat "Pasangan ulang"). Ref boleh tidak ada: foto tetap bisa diproses, lalu diselaraskan
manual dengan titik JSON (lihat "Penyelarasan manual").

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

`run.bat` meneruskan semua argumennya ke perintah di atas (`--port 8765` sudah terpasang; port yang Anda tulis
menggantikannya), misalnya:

```
run.bat --dataset "E:\DATASET LAIN" --no-browser
run.bat --port 9000 --workspace "D:\SKRIPSI\workspace-uji"
```

Server hanya menerima akses dari `127.0.0.1` atau `localhost`. Selama berjalan, server menulis
`workspace\.server.lock` (berisi PID-nya) dan menghapusnya saat berhenti normal.
## Alur kerja

1. **Proses**: di halaman daftar klik "Proses semua yang belum" (sekitar 10-15 detik per foto di CPU; model dimuat saat pertama dipakai).
2. **Review**: klik sebuah foto, periksa polygon, perbaiki yang salah (lihat pintasan).
3. **Enter**: menandai foto `selesai` dan membuka foto berikutnya yang perlu dicek. Bila foto masih punya anotasi
   tanpa polygon (mis. mask kosong atau titik di luar foto) atau titik JSON yang tidak punya anotasi (mis. penyelarasan
   gagal atau anotasi dihapus), muncul konfirmasi berisi jumlahnya. Anotasi tanpa polygon tidak ikut diekspor.
4. **Ekspor**: tombol "Ekspor" di halaman daftar. Bawaan "Foto baru saja": hanya foto `selesai` yang diekspor, lalu
   otomatis menjadi `sudah_diekspor` (lihat "Ekspor dan unggah ke Roboflow").

Arti status:

| Status | Arti |
|---|---|
| `pasangan_bermasalah` | foto atau JSON hilang, JSON rusak, atau UID tidak cocok; pilih ulang pasangan |
| `belum_diproses` | belum dijalankan penyelarasan + SAM |
| `perlu_perhatian` | ada anotasi ber-flag (mis. mask kosong/terlalu kecil/besar, di luar foto, titik di latar, tumpang tindih) atau penyelarasan meragukan |
| `belum_dicek` | sudah diproses, tidak ada flag, belum Anda tandai |
| `selesai` | sudah Anda setujui; ikut diekspor berikutnya |
| `sudah_diekspor` | sudah tertulis di sebuah folder ekspor (diberi tanda otomatis oleh ekspor, tidak bisa diatur tangan); hanya bisa dilihat |

Flag foto:

| Flag | Arti |
|---|---|
| `foto_tidak_ada`, `json_tidak_ada` | file tidak ditemukan (memblokir) |
| `json_rusak` | JSON tidak bisa dibaca atau bentuknya salah, mis. `uid` bukan teks, `pinpoints` bukan daftar (memblokir) |
| `uid_tidak_cocok` | nomor di `uid` JSON berbeda dengan nomor file (memblokir; hilang setelah Pasangan ulang) |
| `uid_diabaikan` | pasangan dipilih manual walau UID berbeda; hanya catatan |
| `ref_tidak_ada` | tidak ada foto ref; hanya catatan, pakai Selaraskan manual |
| `penyelarasan_meragukan` | penyelarasan otomatis gagal atau inlier sedikit |

Flag anotasi: `di_luar_foto`, `mask_kosong`, `mask_terlalu_kecil`, `mask_terlalu_besar`, `tumpang_tindih`, dan
`titik_di_latar`: titik jatuh di latar putih (rata-rata lingkaran radius 4 px di sekitar titik: kecerahan V HSV
> 0,88 × 255 dan saturasi S < 0,12 × 255). Ambang V dikalibrasi pada 287 pin TRAY-003: pin biji punya S minimal 43,9,
kecuali dua pin yang jatuh di celah antarbiji (SCN-0532 p41 dan SCN-0167 p9, S sekitar 11, polygon tetap biji di
sebelahnya). Dengan 0,85, p41 tertandai pada hasil batch awal (V 219,0); dengan 0,88 tidak ada pin yang tertandai,
sementara 72-77% piksel pucat (latar) per foto tetap di atas ambang.

## Pintasan keyboard dan mouse

| Aksi | Fungsi |
|---|---|
| Roda | zoom |
| Tengah / Spasi+seret | geser |
| Seret area kosong | geser |
| Dua jari (touchpad) | geser, cubit: zoom |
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
Klik-klik ini menumpuk (SAM memakai semuanya) tetapi tidak digambar di foto; jumlahnya tampil di panel "Anotasi terpilih".
Tombol "Reset klik +/−" membuang semuanya dan membuat ulang polygon dari titiknya saja. Bila polygon menempel di biji yang salah, lebih cepat seret titiknya ke biji yang benar.
"Edit polygon" untuk merapikan tepi polygon: seret simpul (kotak putih); klik pada sisi polygon (atau bulatan kecil di tengah sisi) untuk menambah simpul baru lalu langsung seret; klik kanan atau Alt+klik pada simpul untuk menghapusnya (minimal 3 simpul). Enter menyimpan, Esc membatalkan. Zoom dulu agar penempatan simpul lebih presisi.

## Penyelarasan manual dan Pasangan ulang

**Selaraskan manual**: pakai bila penyelarasan otomatis meragukan (flag `penyelarasan_meragukan`, inlier sedikit)
atau polygon bergeser dari biji. Klik tombol "Selaraskan manual", lalu klik titik yang sama bergantian di ref dan di foto
(minimal 4 pasang, tersebar), tekan "Hitung (Enter)". Semua anotasi foto itu dibangun ulang dari titik JSON; koreksi
sebelumnya hilang (ada konfirmasi), juga pada foto berstatus `selesai`, yang lalu kembali perlu dicek.

**Tanpa foto ref**: foto tetap `belum_diproses`. Saat diproses, penyelarasan otomatis dilewati, belum ada anotasi,
dan status menjadi `perlu_perhatian` (`penyelarasan_meragukan`). Klik "Selaraskan manual": panel kiri berupa kanvas
kosong seukuran `resolution` JSON berisi titik-titik JSON. Klik sebuah titik JSON (klik dikunci ke titik itu), lalu
biji yang sama di foto; ulangi minimal 4 pasang yang tersebar ke empat sudut, lalu "Hitung (Enter)".

**Pasangan ulang**: untuk foto `pasangan_bermasalah`, pilih file foto, ref, dan JSON yang benar dari tiga daftar di panel
kanan, lalu "Simpan pasangan". Foto kembali `belum_diproses` dan perlu diproses. Pilihan Anda dianggap benar: UID yang
berbeda hanya dicatat sebagai `uid_diabaikan`. JSON yang rusak tetap `json_rusak` dan foto tetap bermasalah.

## Ekspor dan unggah ke Roboflow

Ekspor menulis ke `export/<waktu>/`:

```
export/20261225-143210/
  train/  _annotations.coco.json  + gambar
  valid/  _annotations.coco.json  + gambar
  test/   _annotations.coco.json  + gambar
```

### Dua mode ekspor

Pilihan di sebelah tombol "Ekspor":

- **Foto baru saja** (bawaan): hanya foto `selesai`. Setelah ekspor berhasil, tiap foto yang benar-benar tertulis
  (gambar tersalin dan masuk `images`) menjadi `sudah_diekspor`, dan waktu serta nama folder ekspornya dicatat
  (`meta_export` di file status). Foto yang dilewati (file foto hilang, duplikat, atau file status bermasalah)
  tidak ditandai. Pesan hasil menyebut berapa foto yang ditandai "Sudah diekspor".
- **Ekspor ulang semua (Selesai + Sudah diekspor)**: mengekspor kedua status dan tidak mengubah status apa pun.
  Foto dengan status lain tidak pernah ikut diekspor.

API: `POST /api/export` dengan `{"mode": "baru"}` (bawaan) atau `{"mode": "ulang"}`; bentuk lama
`{"only_done": true|false}` masih diterima (true = baru, false = ulang). Jawabannya menambahkan `n_marked`.

### Foto sudah diekspor

Foto `sudah_diekspor` hanya bisa dilihat: semua perubahan anotasi, Selaraskan manual, Pasangan ulang, dan proses ulang
ditolak (batch terminal dan tombol proses juga melewatinya). Di editor tampil keterangan "hanya bisa dilihat" dan alat
edit dinonaktifkan. Enter dan "berikutnya yang belum selesai" melewatinya.

Untuk mengubahnya, klik **Buka untuk diedit lagi** dan setujui konfirmasi ("Foto ini sudah diekspor/diunggah. Setelah
diedit, hapus versi lamanya di Roboflow lalu unggah ulang."). Foto kembali `selesai`, jadi ikut ekspor baru berikutnya;
catatan `meta_export` lama tetap tersimpan sebagai riwayat. Filter "Sudah diekspor" tersedia di halaman daftar.

### Unggah bertahap ke Roboflow

Ekspor → unggah folder → ulangi untuk foto baru:

1. Tandai foto yang selesai direview sebagai `selesai`.
2. Klik "Ekspor" dengan mode "Foto baru saja"; foto yang tertulis menjadi `sudah_diekspor`.
3. Unggah folder `export/<waktu>/` (tiap split) ke Roboflow.
4. Setelah mereview foto berikutnya, ulangi dari langkah 1. Ekspor berisi foto baru saja, jadi tidak ada foto dobel di Roboflow.
5. Bila sebuah foto yang sudah diunggah harus diperbaiki: "Buka untuk diedit lagi", edit, tandai `selesai`, ekspor baru,
   dan hapus versi lamanya di Roboflow sebelum mengunggah yang baru.

Pembagian mengikuti `rekomendasi_split` pada JSON. Koordinat berada di bingkai foto dataset.
Setelah ekspor, halaman daftar menampilkan jumlah anotasi tanpa polygon yang dilewati dan foto yang filenya hilang
(kotak kuning bila lebih dari nol); rinciannya ada di `export_report.txt` di folder ekspor.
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

## Batch lewat terminal

```
.venv\Scripts\python -m alat_anotasi.batch [--ids 4 167] [--force]
```

Memproses foto `belum_diproses` (dengan `--force` juga `perlu_perhatian` dan `belum_dicek`; `selesai`, `sudah_diekspor` dan
`pasangan_bermasalah` tidak pernah) tanpa membuka browser, lalu menyimpan status ke `workspace/items/`. Tiap foto dimuat
ulang tepat sebelum diproses; foto yang statusnya sudah berubah dilewati (`dilewati`). Bila satu foto gagal, dicetak
`[i/n] SCN-xxxx: GAGAL — <pesan>`, foto lain tetap diproses, dan kode keluar 1.
Data asli TRAY-003 (4 foto, 287 anotasi, SAM mobile_sam.pt, CPU): 46 s total termasuk penyelarasan
(31, 53, 95, 108 anotasi).

**Jangan menjalankan batch terminal dan server bersamaan.** Keduanya mengubah file status yang sama. Pengaman:

- batch terminal menolak berjalan (kode keluar 2) selama `workspace\.server.lock` berisi PID server yang masih hidup;
  tutup server dulu;
- selama batch terminal berjalan, ia menulis `workspace\.batch.lock`; bila server tetap dibuka, tombol proses dan semua
  perubahan anotasi ditolak dengan pesan "Batch terminal sedang berjalan…";
- kunci yang PID-nya sudah mati (mis. jendela ditutup paksa) diabaikan. Bila Windows memakai ulang PID itu untuk
  program lain, kunci bisa tampak hidup: hapus file kuncinya bila Anda yakin batch/server sudah berhenti.

Batch di server ("Proses semua yang belum") memegang kunci data per foto selama sekitar 12-15 detik, jadi editor terasa
tertahan selama batch berjalan: review setelah batch selesai. Untuk batch semalam, matikan mode tidur (sleep) laptop
dan colokkan charger; proses berhenti bila laptop tidur.

## Catatan dan keterbatasan

- Memproses ulang (`--force` atau "Selaraskan manual") membangun ulang anotasi titik JSON foto itu dan menimpa koreksinya
  (anotasi yang ditambah manual tetap ada). Batch (`--force` maupun tombol) tidak pernah memproses foto `selesai` atau `sudah_diekspor`;
  "Selaraskan manual" memproses ulang foto `selesai` setelah konfirmasi, dan foto itu kembali perlu dicek.
- File status disimpan atomik dengan cadangan `workspace\items\<id>.json.bak`. Bila file status rusak, cadangan dipakai;
  bila cadangan juga rusak, file rusak diganti nama menjadi `.json.corrupt` dan foto diinisialisasi ulang dari dataset.
- Hanya biji yang bertitik (pin) yang dianotasi; biji lain di foto diabaikan.
- Berjalan di CPU: pemuatan foto untuk SAM sekitar 1-2 detik, tiap segmentasi sekitar 0,1 detik (lihat benchmark).
- Uji ujung-ke-ujung dengan data asli: `python tools/e2e_check.py` (memakai workspace dan folder ekspor sementara).

