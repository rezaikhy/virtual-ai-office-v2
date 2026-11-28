# Akses dari HP / laptop lain lewat internet (aman, gratis)

Memakai **Tailscale**: jaringan privat terenkripsi antar perangkat milik Anda sendiri.
Aplikasi **tidak** dibuka ke internet publik; hanya perangkat yang login ke akun Tailscale Anda
yang bisa membukanya, lewat HTTPS.

Biaya: paket Tailscale Personal gratis untuk pemakaian pribadi/non-komersial. Pemasangan dan
pembuatan akun dilakukan sendiri oleh Owner; aplikasi ini tidak memasang atau mendaftarkan apa pun.

## Sekali saja

1. **Komputer ini (tempat aplikasi):** pasang Tailscale dari https://tailscale.com/download, lalu login.
2. **HP / laptop lain:** pasang aplikasi Tailscale yang sama, login dengan **akun yang sama**.
3. **Aktifkan HTTPS:** di admin console Tailscale → **DNS** → aktifkan **MagicDNS** dan **HTTPS Certificates**.
4. **Teruskan aplikasi lewat HTTPS (hanya di jaringan privat Anda)** — di PowerShell komputer ini:

   ```powershell
   tailscale serve --bg 5000
   ```

   Perintah ini menampilkan alamat seperti `https://nama-komputer.nama-tailnet.ts.net`.
   Cek kapan saja dengan `tailscale serve status`; matikan dengan `tailscale serve --https=443 off`.

> Jangan memakai `tailscale funnel` — itu membuka aplikasi ke seluruh internet.

## Setiap kali ingin diakses dari luar

Hentikan server biasa (Ctrl + C) lalu jalankan mode jarak jauh:

```powershell
.\start-remote.ps1
```

Buka alamat `https://...ts.net` tadi di HP/laptop (Tailscale di perangkat itu harus aktif).

## Yang dilakukan mode jarak jauh (`OFFICE_REMOTE=1`)

- Mode debug Flask **dimatikan** (debugger tidak pernah terbuka ke perangkat lain).
- Cookie sesi hanya dikirim lewat HTTPS; header HSTS aktif.
- Alamat IP asli perangkat terbaca, sehingga batas 5 percobaan login/menit berlaku per perangkat.
- Aplikasi tetap hanya mendengar di `127.0.0.1` (tidak ada port yang dibuka di router/firewall).
- Semua pengaman lain tetap: login wajib, CSRF, hak akses Owner/Agent, audit log, sesi 30 menit.

## Saran keamanan

- Gunakan password akun aplikasi yang kuat (minimal 12 karakter; ganti di menu Pengaturan).
- Aktifkan verifikasi dua langkah di akun Tailscale / akun login yang Anda pakai untuk Tailscale.
- Hapus perangkat yang hilang dari admin console Tailscale (menu Machines).
- Fitur agen Claude tetap berjalan di komputer ini dengan akun Pro Anda; mengaksesnya dari HP
  tetap memakai kuota langganan yang sama, tanpa API berbayar.
