# Aturan proyek

## Biaya & tagihan (wajib)
- Jangan menambahkan, mengonfigurasi, atau menjalankan apa pun yang menimbulkan biaya atau tagihan
  (API berbayar seperti Claude API/API key, layanan/hosting berbayar, langganan, dependensi berbayar,
  kredit penggunaan) sebelum Owner menyetujuinya secara eksplisit. Jelaskan biayanya dan tunggu persetujuan.
- Utamakan solusi gratis dan lokal.
- Claude hanya boleh dipakai lewat Claude Code CLI yang login dengan akun langganan Owner
  (`agent_runner.py`), tidak pernah lewat API key.

## Setiap kali memperbarui proyek
1. Jalankan seluruh test, termasuk penjaga biaya:
   `.venv\Scripts\python -m unittest discover -s tests -v`
   `tests/test_no_paid_services.py` harus lulus: tanpa paket baru di luar daftar izin, tanpa import
   SDK/HTTP client layanan luar, tanpa URL/penanda API berbayar, frontend hanya memanggil server sendiri.
2. Jangan mengubah daftar izin di test itu tanpa persetujuan Owner; bila disetujui, sebutkan di pesan commit.
3. Laporkan ke Owner bahwa pemeriksaan biaya sudah dijalankan dan hasilnya.

Aturan pemeriksaan ada di `cost_guard.py`. Di aplikasi, Zahra (AI Manager) menjalankannya otomatis
setiap aplikasi start dan atas permintaan Owner; hasilnya tercatat di audit log dan tampil di Beranda.

## Memulai sesi baru (hemat kuota)
- Perintah: `/mulai` di awal sesi, `/serah-terima` di akhir sesi (`.claude/commands/`).
- Baca `docs/STATUS.md` dulu: kondisi proyek, keputusan, dan pekerjaan tertunda. Jangan menelusuri seluruh kode
  bila tidak perlu; buka hanya berkas yang relevan dengan permintaan.
- Server berjalan otomatis di latar belakang. Setelah update: `.\scripts\server.ps1 restart`
  (bukan menjalankan `app.py` di terminal, karena port 5000 sudah dipakai server latar belakang).
- Selesai update: perbarui `docs/STATUS.md` (fitur, migrasi terakhir, jumlah test, pekerjaan tertunda).
