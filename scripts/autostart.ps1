# Server Virtual AI Office otomatis jalan saat Anda login ke Windows (folder Startup; tanpa admin, gratis).
#   .\scripts\autostart.ps1            pasang
#   .\scripts\autostart.ps1 -Remove    lepas
param([switch]$Remove)
$ErrorActionPreference = "Stop"
$Launcher = Join-Path ([Environment]::GetFolderPath("Startup")) "VirtualAIOffice.cmd"
$Script = Join-Path $PSScriptRoot "server.ps1"
if ($Remove) {
    Remove-Item $Launcher -ErrorAction SilentlyContinue
    Write-Output "Autostart dilepas."
    return
}
$content = "@echo off`r`n" +
    "powershell.exe -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$Script`" -Action start`r`n"
Set-Content -Path $Launcher -Value $content -Encoding ascii
Write-Output "Autostart dipasang: $Launcher"
