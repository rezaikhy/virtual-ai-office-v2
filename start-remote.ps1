# Jalankan Virtual AI Office untuk diakses dari HP/laptop lain lewat Tailscale (privat, HTTPS).
# Aplikasi tetap hanya mendengar di 127.0.0.1; Tailscale Serve yang meneruskan dengan HTTPS.
# JANGAN gunakan "tailscale funnel" - itu membuka aplikasi ke seluruh internet.
Set-Location -Path $PSScriptRoot
$env:OFFICE_REMOTE = "1"
& .\.venv\Scripts\python.exe app.py
