# Status Proyek — Virtual AI Office V2

Berkas serah-terima antarsesi Claude Code. Sesi baru cukup membaca ini + `CLAUDE.md`,
tanpa membaca ulang riwayat percakapan lama (hemat kuota).
Mulai sesi: ketik `/mulai` (boleh ditambah pekerjaan, mis. `/mulai lanjutkan skill YouTube`).
Akhiri sesi: ketik `/serah-terima` (boleh ditambah catatan) untuk memperbarui berkas ini dan push.

Terakhir diperbarui: 29 Nov 2026

## Kondisi saat ini
- Berjalan: Flask + SQLite, server otomatis start saat login Windows (`scripts\server.ps1`, autostart di folder Startup).
- Akses HP/laptop lain: Tailscale Serve, tailnet saja (https://csoamb.taila0a370.ts.net). Jangan pakai funnel.
- Agen bekerja lewat Claude Code CLI dengan akun **Pro** Owner (kredit penggunaan OFF, US$0). Tanpa API key.
- Migrasi terakhir: `008_task_memory`. Test: 54 lulus. Penjaga biaya: 10 cek, AMAN (29 Nov).

## Fitur utama (sudah selesai)
- Kantor virtual isometrik, agen jalan-jalan & ngobrol (tanpa kuota), cari/filter per divisi & nama.
- Tugas: buat/edit/hapus, level Claude sesuai kesulitan (Haiku/Sonnet/Opus), "Mulai sekarang / sesuai jadwal".
- Tugas Rutin: jam + hari, mode Manual/Otomatis, pop-up notifikasi HP/laptop. Bisa dibuat dari form Tugas Baru.
- Skill divisi (`agent_skills/<divisi>/*.md`, mis. Ponytail untuk Software, YouTube + Humanizer untuk Content, Humanizer untuk QA) + halaman Skill Divisi.
- Skill YouTube: ringkasan Indonesia di `agent_skills/content/youtube.md` (sumber MIT ditinjau di `_review\youtube-agent-skill`,
  aman: skrip hanya stdlib, tanpa jaringan/API). 11 skill asli `yt-*` juga terpasang di `~/.claude/skills` (global).
- Skill Humanizer: ringkasan Indonesia di `agent_skills/content/humanizer.md` dan `agent_skills/qa/humanizer.md`
  (dari plugin humanizer 4.0.0, MIT, ditinjau aman; plugin aslinya terpasang global).
- **Zahra** (AI Manager) = pengawas tunggal (Virtual Assistant sudah digabung ke Zahra, migrasi 007):
  pengawasan tiap 30 detik (deadline, macet, persetujuan, gagal, alamat/kunci API berbayar di hasil),
  laporan progres harian 17:00, pemeriksaan biaya saat start + tiap 6 jam. Semua lokal, tanpa kuota.
- Batas sesi Claude habis → tugas **ditunda** (bukan gagal), dilanjutkan otomatis setelah reset,
  dengan **peta memori** ringkas per tugas (`task_memory`).

## Pekerjaan tertunda
1. (Usulan, belum disetujui) Tempat Sampah tugas + tombol pulihkan versi + backup otomatis harian.

## Alur kerja setiap update (ringkas)
1. Kerjakan perubahan + test baru bila ada logika baru.
2. `.venv\Scripts\python -m unittest discover -s tests -v` (termasuk penjaga biaya) harus lulus.
3. Migrasi baru: `.venv\Scripts\python migrate.py` (backup otomatis).
4. `.\scripts\server.ps1 restart` (menolak bila Claude sedang bekerja).
5. Commit + push ke `main`, perbarui berkas ini, laporkan hasil pemeriksaan biaya ke Owner.
