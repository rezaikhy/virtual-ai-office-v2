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
- Migrasi terakhir: `010_task_lead`. Test: 58 lulus. Penjaga biaya: 10 cek, AMAN (29 Nov, cek akhir sesi).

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
- **Tugas untuk Zahra** (PIC Zahra): penanda oranye di mejanya -> Zahra jalan ke meja -> dicek (~20 dtk,
  penanda hijau) -> pilih divisi via kata kunci lokal (`supervisor.DEPT_KEYWORDS`) & teruskan ke Team Lead divisi
  -> briefing di Ruang Meeting bersama SEMUA agen aktif divisi itu (~45 dtk) -> agen divisi mulai; selama Claude
  bekerja, Zahra & tim duduk di meja masing-masing dengan gelembung "💻 Proses…". Animasi dari `dispatch` di `/api/office`.
- Peta: nama divisi + jumlah aktif tampil di luar peta (legenda di bawah peta, bisa diklik); ruang 1 sel muat 6 meja.
- **Pembagian dalam divisi**: Zahra (agen utama) meneruskan ke Team Lead (`tasks.lead_id`, jabatan memuat "Lead")
  yang hanya mengawasi & melapor ke Zahra (laporan di deskripsi persetujuan tiap tahap). Pekerja tiap tahap = anggota
  yang jabatannya cocok (`supervisor.STAGE_ROLES`, mis. Riset->Strategist, Produksi->Producer, Posting->Specialist),
  bergilir agar semua anggota kebagian. Peta: Lead "👀 Mengawasi" di mejanya, Zahra "📋 Koordinasi".
- **Alur bertahap** (`tasks.stage`): Riset -> Produksi -> Posting -> Analisa; tiap tahap minta persetujuan Owner,
  catatan persetujuan (maks 2000) + hasil tahap sebelumnya diteruskan ke prompt tahap berikutnya.
- **Riset web** (`tasks.web_research`): agen hanya dapat WebSearch/WebFetch (baca halaman publik), kuota Pro, maks 5 cari + 5 halaman.
- **Hemat kuota Pro**: tahap Posting pakai Haiku (`STAGE_MAX_DIFFICULTY`), skill bertanda `when:` hanya dikirim bila
  tugas menyebut kata kuncinya, tugas bertahap tanpa memori ganda, keluaran diminta ringkas, chat hanya nama skill.
- Halaman persetujuan menampilkan hasil kerja yang diajukan; catatan multi-baris (maks 2000) di daftar & detail.
- Agen dengan tugas belum selesai tetap di mejanya ("💻 Proses…" / "⏳ Menunggu Owner"); Ruang Meeting khusus briefing.

## Pekerjaan tertunda
1. **Tugas #2** (YouTube, niche AI praktis): Riset, Produksi, Posting selesai. **Persetujuan #5 menunggu** data hasil
   3 video (tayang 12/19/26 Des) — Owner tempel link + views/CTR/durasi/retensi/subscriber ~28 Des, lalu Setujui ->
   Analisa oleh Naya (diawasi Zul). Jangan Tolak (tugas jadi gagal).
2. **Akun YouTube** (Owner memilih menghubungkan): BELUM dipasang. Butuh project Google Cloud + YouTube Data API v3
   + OAuth, dan paket/HTTP client baru = ubah daftar izin penjaga biaya -> wajib persetujuan Owner dulu.
   Sementara: tahap Posting = paket unggah, Owner unggah manual & tempel data hasil di catatan persetujuan.
3. Menolak persetujuan tahap = tugas gagal (belum ada "ulangi tahap dengan revisi").
4. (Usulan) Catat token/langkah per pengerjaan Claude agar pemakaian kuota bisa dipantau.
5. (Usulan, belum disetujui) Tempat Sampah tugas + tombol pulihkan versi + backup otomatis harian.

## Alur kerja setiap update (ringkas)
1. Kerjakan perubahan + test baru bila ada logika baru.
2. `.venv\Scripts\python -m unittest discover -s tests -v` (termasuk penjaga biaya) harus lulus.
3. Migrasi baru: `.venv\Scripts\python migrate.py` (backup otomatis).
4. `.\scripts\server.ps1 restart` (menolak bila Claude sedang bekerja).
5. Commit + push ke `main`, perbarui berkas ini, laporkan hasil pemeriksaan biaya ke Owner.
