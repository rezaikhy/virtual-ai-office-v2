# Pengelola server Virtual AI Office (mode remote/Tailscale), berjalan tersembunyi di latar belakang.
#   .\scripts\server.ps1 status | start | stop | restart   [-Force]
# stop/restart menolak bila agen sedang mengerjakan tugas dengan Claude (kecuali -Force),
# agar pengerjaan tidak terputus dan kuota tidak terbuang.
# Aplikasi hanya mendengar di 127.0.0.1; Tailscale Serve (tailnet saja) yang meneruskan. JANGAN pakai funnel.
param(
    [ValidateSet("status", "start", "stop", "restart")][string]$Action = "status",
    [switch]$Force
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Root ".venv\Scripts\python.exe"
$PidFile = Join-Path $Root "instance\server.pid"
$LogDir = Join-Path $Root "instance\logs"
$Health = "http://127.0.0.1:5000/api/health"

function Get-ServerProcess {
    if (-not (Test-Path $PidFile)) { return $null }
    $procId = [int](Get-Content $PidFile -Raw).Trim()
    $proc = Get-Process -Id $procId -ErrorAction SilentlyContinue
    if ($proc -and $proc.ProcessName -like "python*") { return $proc }
    return $null
}

function Test-Health {
    try { return (Invoke-WebRequest -Uri $Health -UseBasicParsing -TimeoutSec 3).StatusCode -eq 200 }
    catch { return $false }
}

function Get-RunningTasks {
    # Tanpa tanda kutip ganda: PowerShell 5.1 merusaknya saat diteruskan ke program lain.
    $code = "import os,sqlite3;p=os.environ.get('OFFICE_DB_PATH') or r'$Root\instance\office_v2.db';" +
            "print(sqlite3.connect(p).execute('select count(*) from task_runs where status=?',('running',)).fetchone()[0])"
    $out = & $Python -c $code
    if ($LASTEXITCODE -ne 0 -or "$out" -notmatch '^\d+$') { return -1 }   # tidak pasti -> anggap sibuk
    return [int]$out
}

function Start-Server {
    if (Get-ServerProcess) { Write-Output "Server sudah berjalan."; return }
    if (Test-Health) { Write-Output "Port 5000 sudah dipakai server lain (mis. dijalankan manual di terminal)."; return }
    New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
    $log = Join-Path $LogDir "server.log"
    $err = Join-Path $LogDir "server-error.log"
    foreach ($f in @($log, $err)) { if (Test-Path $f) { Move-Item -Force $f "$f.1" } }
    $env:OFFICE_REMOTE = "1"
    $proc = Start-Process -FilePath $Python -ArgumentList "app.py" -WorkingDirectory $Root -WindowStyle Hidden `
        -RedirectStandardOutput $log -RedirectStandardError $err -PassThru
    Set-Content -Path $PidFile -Value $proc.Id -Encoding ascii
    for ($i = 0; $i -lt 30; $i++) {
        if (Test-Health) { Write-Output "Server berjalan (PID $($proc.Id))."; return }
        if ($proc.HasExited) { break }
        Start-Sleep -Seconds 1
    }
    Write-Output "Server belum merespons; lihat $err"
    exit 1
}

function Stop-Server {
    $proc = Get-ServerProcess
    if (-not $proc) { Write-Output "Server (dari skrip ini) tidak berjalan."; return }
    $busy = Get-RunningTasks
    if ($busy -ne 0 -and -not $Force) {
        if ($busy -lt 0) { Write-Output "Tidak bisa memastikan tugas yang sedang dikerjakan; server tidak dihentikan. Pakai -Force bila yakin." }
        else { Write-Output "Ditunda: $busy tugas sedang dikerjakan Claude. Coba lagi nanti, atau pakai -Force." }
        exit 2
    }
    Stop-Process -Id $proc.Id -Force
    Remove-Item $PidFile -ErrorAction SilentlyContinue
    Write-Output "Server dihentikan."
}

switch ($Action) {
    "status" {
        $proc = Get-ServerProcess
        if ($proc) { Write-Output "Berjalan (PID $($proc.Id)); sehat: $(Test-Health)" }
        elseif (Test-Health) { Write-Output "Berjalan di luar skrip ini (mis. terminal manual)." }
        else { Write-Output "Tidak berjalan." }
    }
    "start" { Start-Server }
    "stop" { Stop-Server }
    "restart" { Stop-Server; Start-Server }
}
