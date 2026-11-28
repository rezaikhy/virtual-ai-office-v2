---
description: Mulai sesi baru — baca serah-terima terbaru di docs/STATUS.md lalu siap melanjutkan
argument-hint: "[pekerjaan yang ingin dilanjutkan, opsional]"
---

Mulai sesi baru proyek ini dengan hemat kuota. Jawab dalam Bahasa Indonesia.

1. Baca `docs/STATUS.md` (catatan serah-terima). Jangan menelusuri kode lain dulu.
2. Cek singkat, tanpa membuka berkas lain:
   - `git status --short` dan `git log --oneline -5`
   - `powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\server.ps1 status`
3. Laporkan ke Owner dalam maksimal 10 baris:
   - kondisi proyek (migrasi terakhir, jumlah test, status penjaga biaya terakhir yang tercatat);
   - status server;
   - perubahan yang belum di-commit (jika ada) dan commit terakhir;
   - daftar pekerjaan tertunda dari STATUS.md.
4. Jika ada permintaan berikut, langsung kerjakan setelah laporan di atas, dengan membuka hanya berkas yang relevan:
   $ARGUMENTS

Jika tidak ada permintaan, tanyakan pekerjaan mana yang ingin dilanjutkan.
