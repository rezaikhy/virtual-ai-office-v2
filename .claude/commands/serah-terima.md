---
description: Akhiri sesi — perbarui docs/STATUS.md dengan update terakhir untuk serah-terima sesi berikutnya
argument-hint: "[catatan tambahan untuk sesi berikutnya, opsional]"
---

Akhiri sesi ini dengan memperbarui catatan serah-terima. Jawab dalam Bahasa Indonesia.

1. Kumpulkan perubahan sejak serah-terima terakhir:
   - `git log --oneline <commit terakhir yang mengubah docs/STATUS.md>..HEAD`
     (cari dengan `git log -1 --format=%H -- docs/STATUS.md`)
   - `git status --short` untuk perubahan yang belum di-commit.
   Jika ada perubahan kode yang belum di-commit, tanyakan Owner dulu apakah ikut di-commit.
2. Jalankan pemeriksaan wajib:
   - `.venv\Scripts\python -m unittest discover -s tests` (termasuk penjaga biaya `tests/test_no_paid_services.py`)
   - nama migrasi terakhir di folder `migrations/`
   - `powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\server.ps1 status`
3. Perbarui `docs/STATUS.md`, tetap ringkas (di bawah ~80 baris). Ubah hanya yang berubah:
   - tanggal "Terakhir diperbarui" (hari ini);
   - "Kondisi saat ini": migrasi terakhir, jumlah test lulus, hasil penjaga biaya;
   - "Fitur utama": tambahkan fitur baru dalam satu baris per fitur, gabungkan bila mirip;
   - "Pekerjaan tertunda": hapus yang selesai, tambahkan yang baru atau yang belum selesai di sesi ini,
     serta catatan dari Owner: $ARGUMENTS
   - jika ada keputusan penting dari Owner sesi ini (mis. aturan biaya, penggabungan agen), catat satu baris.
4. Jika pekerjaan tertunda berubah, sesuaikan juga memori proyek (berkas `pending-*.md` di folder memori).
5. Commit `docs/STATUS.md` (beserta perubahan yang disetujui) dengan pesan `Serah terima: <ringkasan singkat>`,
   lalu push ke `main`.
6. Laporkan ke Owner: ringkasan isi serah-terima, hasil test & penjaga biaya, dan commit-nya.
   Ingatkan: sesi berikutnya cukup mulai dengan `/mulai`.
