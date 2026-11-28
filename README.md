# Virtual AI Office V2

Kantor virtual lokal (Flask + SQLite) untuk mengelola agen, departemen, tugas, persetujuan Owner, laporan, dan notifikasi.

## Menjalankan

```powershell
cd D:\Project\virtual-ai-office-v2
.venv\Scripts\python migrate.py      # sekali setelah update kode; backup otomatis sebelum migrasi
.venv\Scripts\python app.py          # buka http://127.0.0.1:5000
```

Sehari-hari server berjalan otomatis di latar belakang (mode remote/Tailscale) setiap login Windows:

```powershell
.\scripts\server.ps1 status      # cek
.\scripts\server.ps1 restart     # setelah update; menolak bila agen sedang bekerja dengan Claude
.\scripts\autostart.ps1          # pasang autostart (sudah terpasang); -Remove untuk melepas
```

Log server: `instance\logs\server.log` dan `server-error.log`.

Database baru (instalasi kosong): `.venv\Scripts\python database.py`, lalu `create_owner.py`.

## Pengujian

```powershell
.venv\Scripts\python -m unittest discover -s tests -v
```

Test memakai salinan database sementara, database utama tidak disentuh.

## Backup & pemulihan

- Backup manual: **Pengaturan → Backup Database → Backup sekarang** (Owner), atau otomatis saat `migrate.py` menerapkan migrasi. File ada di `backups\`.
- Pulihkan: hentikan aplikasi, lalu salin file backup menimpa `instance\office_v2.db`:

```powershell
Copy-Item backups\<nama-file>.db instance\office_v2.db
```

## Struktur

- `app.py` — konfigurasi, keamanan, dan seluruh route
- `services.py` — helper DB, audit, notifikasi, label status, format waktu
- `migrate.py` + `migrations\*.sql` — migrasi bernomor yang tercatat di tabel `schema_migrations`
- `templates\` — `base.html` (layout), `_macros.html`, satu template per halaman
- `static\js\office.js` — peta kantor isometrik (SVG) dari `/api/office`

## Catatan

- Agen mengerjakan tugas lewat Claude Code CLI dengan akun langganan Pro Owner (tanpa API key); lihat `CLAUDE.md`.
- Status proyek, keputusan, dan pekerjaan tertunda: `docs\STATUS.md`.
- Waktu `created_at` disimpan UTC (bawaan SQLite) dan ditampilkan dalam zona waktu komputer; deadline disimpan sebagai waktu lokal.
