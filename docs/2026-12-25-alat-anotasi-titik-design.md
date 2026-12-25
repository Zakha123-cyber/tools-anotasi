# Desain: Alat Anotasi Otomatis Berbasis Titik (Pinpoint → Polygon)

Tanggal: 2026-12-25
Status: draf, menunggu persetujuan

## 1. Latar belakang dan tujuan

Dataset skripsi (deteksi cacat biji kopi, YOLOv11 + CBAM) berisi foto nampan biji kopi yang sangat padat (±1.500 biji per foto). Seorang rekan sudah menyusun biji cacat di nampan dan menandai posisi setiap biji cacat beserta kelasnya. Tugas pengguna adalah menganotasi biji-biji bertitik tersebut di Roboflow. Jika dilakukan manual, satu foto bisa berisi 30–60 polygon, dan prosesnya sangat lama.

Alat ini mengubah titik rekan menjadi polygon anotasi secara otomatis. Pengguna lalu **memeriksa dan mengoreksi** hasilnya di aplikasi web lokal sebelum mengekspor file yang siap diunggah manual ke Roboflow.

Ukuran keberhasilan: waktu per foto turun dari menggambar semua polygon menjadi sekadar memeriksa dan mengoreksi beberapa titik, dan setiap anotasi yang diekspor sudah dilihat manusia.

## 2. Data masukan (sudah diperiksa)

Lokasi: `D:\SKRIPSI\DATASET\`

| Folder | Contoh | Isi |
|---|---|---|
| `DATASET GAMBAR\` | `SCN_004.jpg` | Foto dataset yang sebenarnya. 1728×1728, RGB. **Inilah yang dianotasi dan diunggah.** |
| `DATASET REFERENSI TITIK GAMBAR\` | `SCN-0004_ref.png` | Foto referensi tempat rekan menaruh titik. 1408×1408, RGBA. Berisi lingkaran berlabel kode kelas, label grid A–E/1–5, label "▲ ATAS (TOP)" di atas tengah, dan bar legenda gelap di bawah (±7% tinggi gambar). |
| `DATASET REFERENSI TITIK JSON\` | `SCN-0004_coords.json` | Metadata + `pinpoints`. |

Struktur JSON:

```json
{
  "uid": "SCN-0004", "grade": "Grade 1: Specialty",
  "total_full_defect_units": 0, "target_defect_beans": 31, "placed_beans": 31,
  "tray_group_id": "TRAY-003", "step_in_tray": 1, "chain_length": 4,
  "rekomendasi_split": "Train", "tray_orientation_deg": 0,
  "resolution": {"width": 1408, "height": 1408, "aspect_ratio": "1:1"},
  "exported_at": "...",
  "pinpoints": [
    {"index": 1, "class_name": "severe_insect_damage_beans", "code": "SI",
     "x_px": 179, "y_px": 128, "x_norm": 0.127, "y_norm": 0.091}
  ]
}
```

Temuan penting:

- **Foto referensi dan foto dataset adalah dua pemotretan berbeda dari susunan biji yang sama.** Kamera, warna, bingkai, dan skalanya berbeda. Koordinat JSON berada di bingkai foto referensi (1408²). Menskalakan `x_norm`/`y_norm` langsung ke foto dataset menghasilkan titik yang meleset.
- **Prototipe penyelarasan sudah terbukti pada SCN-0004.** Langkahnya: grayscale + CLAHE, SIFT (8.000 fitur), FLANN + ratio test 0,75, lalu homografi RANSAC (ambang 4 px). Hasilnya 75 kecocokan dan 35 inlier. Homografi kira-kira skala 1,33 (x) / 1,48 (y) plus translasi kecil. Pengguna sudah memeriksa hasil overlay dan menyatakannya **benar**. Jumlah 35 inlier masih tipis, jadi ketahanannya pada foto lain belum terbukti.
- Penamaan file tidak seragam (`SCN_004` vs `SCN-0004`), jadi pasangan dicocokkan lewat **angka ID**. Sampel pertama (`SCN_197.jpg` + `SCN-0197_coords.json` yang isinya `uid: SCN-0449`) menunjukkan pasangan bisa salah. Ketidakcocokan uid dan nama file harus diperingatkan.
- `placed_beans` bisa lebih kecil dari `target_defect_beans` (contoh 45/57). Ini informasi saja, tidak memerlukan penanganan khusus.
- Kelas yang terlihat sejauh ini (kode → class_name): SI severe_insect_damage_beans, SL slight_insect_damage_beans, PS partial_sour_beans, PB partial_black_beans, BR broken_beans, FL floater_beans, IM immature_beans, WD withered_beans, SH shell_beans, HL hull_beans. Total ada 16 kelas. Daftar lengkap dibentuk dari semua JSON yang dibaca, tidak di-hardcode.
- Jumlah total foto belum diketahui (sumbernya di Google Drive). Asumsikan ratusan.

### 2.1 Rantai nampan (diperiksa pada TRAY-003, 4 step)

| Step | ID | Grade | Biji | Penyelarasan (good / inlier) | Homografi (skala x, y) |
|---|---|---|---|---|---|
| 1 | SCN-0004 | Grade 1 | 31 | 72 / 32 | 1,337 / 1,483 |
| 2 | SCN-0167 | Grade 2 | 53 | 60 / 32 | 1,332 / 1,479 |
| 3 | SCN-0532 | Grade 3 | 95 | 59 / 32 | 1,318 / 1,461 |
| 4 | SCN-0612 | Grade 4 | 108 | 69 / 31 | 1,312 / 1,463 |

- **Kumulatif.** JSON tiap step mencatat **semua** biji cacat di nampan pada step itu, bukan hanya yang baru. Seluruh titik step sebelumnya muncul lagi di step berikutnya dengan koordinat ref yang **identik (selisih 0 px) dan kelas yang sama** (31/31, 53/53, 95/95).
- Foto ref tiap step adalah pemotretan baru (selisih piksel rata-rata ±45 antar step), sedangkan posisi titik lama tetap. Artinya biji lama tidak dipindah dan kamera ref relatif tetap.
- **Konsekuensi untuk desain:** setiap foto bisa diproses **mandiri**. Tidak perlu membawa anotasi antar foto.
- Penyelarasan stabil di keempat step: ±31–32 inlier, dan homografinya hampir sama (skala anisotropik ±1,32 × 1,47). Ini bisa dipakai sebagai acuan kewajaran homografi. Pengguna sudah memeriksa overlay step 1 dan menyatakannya benar. Overlay step 4 (108 titik) juga tampak jatuh di biji yang sesuai.
- Ada kode kelas baru di step 3–4: **FD** (class_name dibaca dari JSON).
- Semua sampel memiliki `tray_orientation_deg: 0`.

## 3. Keputusan pengguna

1. **Pendekatan B:** pipeline otomatis + aplikasi web lokal untuk review dan koreksi sebelum ekspor.
2. **Nama kelas mengikuti `class_name` di JSON** apa adanya (mis. `slight_insect_damage_beans`).
3. **Hanya biji bertitik yang dianotasi.** Biji lain tidak diberi label apa pun.
4. **Berjalan lokal di laptop.** Tidak ada integrasi API Roboflow. Pengguna mengunggah hasil ekspor secara manual.

## 4. Pendekatan yang dipertimbangkan

| | Pendekatan | Kelebihan | Kekurangan | Status |
|---|---|---|---|---|
| A | Script batch + gambar preview, koreksi di editor Roboflow | Paling cepat dibuat | Koreksi baru bisa setelah diunggah; titik yang meleset harus digambar ulang manual | Tidak dipilih |
| **B** | **Pipeline + aplikasi web review lokal** | Pengguna bisa menggeser titik lalu polygon dibuat ulang otomatis; data yang diunggah sudah bersih | Kira-kira 2× usaha pembuatan | **Dipilih pengguna** |
| C | Kotak ukuran tetap di sekitar titik, tanpa segmentasi | Sangat cepat | Biji miring/berbeda ukuran terpotong; buruk untuk biji padat | Ditolak |
| — | Extension browser di dalam Roboflow | Bekerja di dalam Roboflow | Penyelarasan citra berat dijalankan di browser; rentan rusak saat UI Roboflow berubah | Ditolak |

## 5. Cara kerja

### 5.1 Pemasangan pasangan dan validasi
- Pindai ketiga folder, ekstrak angka ID dari nama file, lalu bentuk triplet (foto, ref, json).
- Laporkan: foto tanpa JSON, JSON tanpa foto, ref tanpa pasangan, dan `uid` JSON yang tidak sama dengan ID nama file. Triplet bermasalah tetap tampil di daftar dengan status peringatan, tetapi tidak diproses sampai pengguna menanganinya.
- Penanganan di UI: pengguna bisa memilih ulang pasangan file untuk triplet tersebut secara manual.
- Tampilkan juga `tray_group_id` dan `step_in_tray`, dan izinkan daftar diurutkan atau dikelompokkan per tray.
- Foto referensi PNG bersifat opsional untuk anotasi, tetapi **wajib untuk penyelarasan otomatis**. Tanpa ref, gunakan penyelarasan manual (5.2).

### 5.2 Penyelarasan (ref → foto)
- Metode dasarnya seperti prototipe (§2). Sebelum ekstraksi fitur, **masking** area pada foto ref yang bukan biji: bar legenda bawah, label "ATAS (TOP)", label grid, dan lingkaran titik itu sendiri (radius ±15 px di sekitar tiap pinpoint), supaya tidak menghasilkan fitur palsu.
- Ukur kualitas: jumlah inlier, rasio inlier, dan kewajaran homografi (skala dalam rentang wajar, tidak ada flip, determinan positif). Acuan dari TRAY-003: ±31–32 inlier dan skala ±1,32 × 1,47.
- Rotasi tidak boleh dianggap tidak wajar. Jika suatu saat `tray_orientation_deg` bukan 0, penyelarasan berbasis fitur tetap harus bisa menangani foto yang terputar, dan nilai tersebut ditampilkan di UI sebagai informasi. Jika di bawah ambang, beri status **"penyelarasan meragukan"**. Ambangnya dikalibrasi builder pada beberapa foto.
- Builder boleh meningkatkan ketahanan (mis. menyamakan skala dulu, mencoba beberapa konfigurasi, atau matcher lain) selama tetap jalan di CPU.
- **Cadangan manual:** di UI, pengguna mengklik ≥4 pasang titik yang bersesuaian (ref ↔ foto), lalu homografi dihitung dari pasangan itu.
- Pengguna bisa melihat foto ref dan foto dataset berdampingan atau dengan toggle untuk membandingkan posisi titik.

### 5.3 Segmentasi (titik → polygon)
- Model segmentasi berbasis prompt titik (keluarga SAM). Setiap pinpoint yang sudah dipetakan ke foto dataset dijadikan prompt positif.
- Berjalan di **CPU**. Embedding gambar dihitung sekali per foto dan **di-cache**, sehingga mengulang segmentasi satu titik di UI terasa instan (hanya decoder yang jalan).
- Pascaproses: pilih mask yang memuat titik, buang mask yang ukurannya tidak wajar dibanding ukuran biji tipikal di foto itu, ambil kontur terbesar, lalu sederhanakan menjadi polygon.
- Beri tanda: mask terlalu kecil/besar, mask dua titik saling tumpang-tindih secara signifikan, dan titik yang jatuh di latar putih.
- Seluruh foto bisa diproses **batch di latar belakang** (mis. semalam) sebelum review, supaya saat review tidak perlu menunggu.

### 5.4 Aplikasi review (web lokal, `localhost`)

**Halaman daftar**
Semua foto dengan status (Belum diproses / Perlu perhatian / Belum dicek / Selesai), jumlah anotasi, kualitas penyelarasan, dan filter per status.

**Halaman editor per foto**
- Foto dataset dengan polygon berwarna per kelas dan label kode. **Zoom dan pan wajib**, karena biji di foto berukuran ±40 px.
- Panel samping: daftar anotasi (kode, kelas, tanda masalah) dan metadata JSON (grade, placed/target, split).
- Aksi:
  - pilih anotasi;
  - **geser titik → segmentasi ulang otomatis**;
  - tambah klik positif/negatif untuk memperbaiki mask;
  - ubah kelas;
  - hapus anotasi;
  - tambah anotasi baru (klik biji + pilih kelas);
  - geser simpul polygon secara manual sebagai jalan terakhir (prioritas rendah, karena model skripsi adalah YOLOv11 **deteksi** dan polygon hanya dipakai agar box hasil konversi lebih rapat);
  - tandai foto **Selesai**.
- Toggle/berdampingan dengan foto ref untuk mencocokkan.
- Pintasan keyboard untuk aksi yang sering dipakai (mis. foto berikutnya, tandai selesai, hapus).
- **Simpan otomatis.** Menutup browser atau aplikasi tidak menghilangkan pekerjaan.

### 5.5 Ekspor
- Format: **COCO JSON dengan segmentasi polygon** + salinan foto dataset asli, dikelompokkan per split berdasarkan `rekomendasi_split` (Train/Valid/Test) supaya bisa diunggah ke Roboflow dengan split yang sesuai.
- Bawaannya hanya foto berstatus **Selesai** yang diekspor. Ada opsi untuk mengekspor semua.
- Kategori kelas memakai `class_name` dari JSON.
- Koordinat ekspor berada di bingkai foto dataset (1728²), bukan bingkai ref.

### 5.6 Pengembangan berikutnya (bukan versi pertama)
Karena rantai bersifat kumulatif, koreksi yang sudah dibuat di step N bisa dipakai lagi sebagai titik awal di step N+1, misalnya titik yang sudah digeser pengguna. Ini butuh penyelarasan foto-ke-foto antar step, jadi ditunda sampai versi pertama terbukti berguna.

## 6. Bukan tujuan
- Tidak mengunggah ke Roboflow lewat API.
- Tidak menganotasi biji tanpa titik (normal).
- Tidak membuat extension browser.
- Tidak melatih model deteksi.

## 7. Yang harus dihindari (anti-goal)
- **Label salah yang lolos tanpa dilihat.** Ekspor bawaan hanya foto yang sudah ditandai Selesai oleh pengguna.
- **Mengubah file sumber** di `D:\SKRIPSI\DATASET\`. Semua keluaran dan status kerja ditulis di folder alat.
- Membutuhkan GPU atau internet saat dipakai sehari-hari. Internet hanya untuk instalasi dan unduh bobot model satu kali.

## 8. Batasan lingkungan
- Windows 11, Intel i5-1135G7, RAM 12 GB, **tanpa GPU NVIDIA**.
- Python 3.12 sistem sudah punya PyTorch 2.6 (CPU), tetapi site-packages sistem berisi paket yang mengunci `numpy<2` (tensorflow, mediapipe). Gunakan **virtual environment terpisah** untuk alat ini.
- Pengguna mahasiswa Informatika dan terbiasa dengan Python, Colab, dan Ultralytics.

## 9. Lokasi
- Kode dan dokumen: `D:\SKRIPSI\ALAT ANOTASI\`.
- Status kerja (cache embedding, hasil penyelarasan, anotasi hasil edit) dan hasil ekspor juga di dalam folder ini, terpisah dari dataset sumber.

## 10. Diserahkan ke builder
- Framework backend dan frontend, struktur kode, dan format penyimpanan status kerja.
- Varian model SAM (mis. MobileSAM, SAM2.1-tiny/small via Ultralytics, atau lainnya). Pilih berdasarkan kualitas mask pada biji padat dan kecepatan di CPU, lalu ukur keduanya pada foto contoh.
- Ambang kualitas penyelarasan dan ambang pascaproses mask.
- Detail tata letak UI dan warna per kelas.
- Cara menjalankan (satu perintah untuk membuka aplikasi).

## 11. Panggilan yang saya buat sendiri (belum dikonfirmasi pengguna)
- Bentuk anotasi **polygon**, bukan bounding box.
- Format ekspor **COCO JSON**, dikelompokkan per `rekomendasi_split`.
- Pasangan file dicocokkan lewat angka ID.
- Ekspor bawaan hanya foto Selesai.
- Tersedia cadangan penyelarasan manual (≥4 pasang titik).
- Lokasi `D:\SKRIPSI\ALAT ANOTASI\`.
- Setiap foto diproses mandiri. Membawa koreksi antar step rantai ditunda (§5.6).
- `tray_orientation_deg` bukan 0 (belum ada contoh) ditangani lewat penyelarasan yang tahan rotasi, bukan dengan memutar gambar saat ekspor.
- Pasangan file yang uid-nya tidak cocok (kasus SCN_197 / SCN-0449) diberi peringatan dan bisa dipasangkan ulang manual di UI. Pencocokan otomatis berbasis isi gambar tidak dibuat.
- Edit simpul polygon manual berprioritas rendah karena model hilirnya adalah deteksi.
