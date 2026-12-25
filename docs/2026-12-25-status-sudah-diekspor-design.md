# Desain kecil: status `sudah_diekspor`

Tanggal: 2026-12-25. Status: disetujui pengguna.

## Tujuan
Pengguna mengekspor dan mengunggah ke Roboflow secara bertahap. Setiap ekspor hanya boleh berisi foto yang baru selesai, supaya tidak ada foto dobel atau versi lama yang tertimpa di Roboflow.

## Keputusan (disetujui pengguna)
1. Status baru `sudah_diekspor`, dengan label UI "Sudah diekspor".
2. Ekspor bawaan hanya mengambil foto berstatus `selesai`. Setelah ekspor berhasil, setiap foto yang benar-benar tertulis (gambar tersalin + entri `images`) otomatis menjadi `sudah_diekspor`. Bersamaan dengan itu dicatat `meta_export = {"at": ISO-8601, "folder": "<nama folder waktu>"}` di ItemState, sebagai field baru dengan default `None`.
3. Pilihan "semua status" diganti dengan "Ekspor ulang semua (Selesai + Sudah diekspor)". Pilihan ini mengekspor kedua status dan **tidak** mengubah status apa pun. Foto dengan status lain tidak pernah ikut ekspor.
4. Foto `sudah_diekspor` hanya bisa dilihat. Semua mutasi anotasi, penyelarasan manual, `/pair` dan proses ulang ditolak dengan 400 berbahasa Indonesia, atau dilewati oleh batch. UI menonaktifkan alat edit dan menampilkan tombol "Buka untuk diedit lagi".
5. "Buka untuk diedit lagi": dialog konfirmasi berisi "Foto ini sudah diekspor/diunggah. Setelah diedit, hapus versi lamanya di Roboflow lalu unggah ulang." Setelah dikonfirmasi, status kembali menjadi `selesai` (lewat endpoint status) sehingga foto ikut di ekspor berikutnya. `meta_export` tetap disimpan sebagai riwayat.
6. Halaman daftar punya chip/filter "Sudah diekspor". Enter (selesai & berikutnya) dan navigasi "berikutnya yang belum selesai" melewati foto ini.
7. Status `sudah_diekspor` tidak pernah ditimpa oleh `process_item`, kecuali dengan `force` dari jalur yang memang diizinkan; tidak ada jalur UI yang memakainya. Batch CLI dan server juga tidak memprosesnya.

## Perbaikan yang ikut
- Sebuah tes (`test_broken_state_file_does_no…`) memanggil ekspor tanpa `export_dir`, sehingga menulis folder kosong ke `export/` yang asli. Tes itu harus memakai `tmp_path`, dan semua tes tidak boleh lagi menyentuh `config.EXPORT_DIR` maupun `config.WORKSPACE` yang asli. Tambahkan fixture `autouse` di `conftest.py` yang mengarahkan keduanya ke `tmp_path`.

## Bukan tujuan
- Integrasi API Roboflow, atau mendeteksi apakah unggahan berhasil.
