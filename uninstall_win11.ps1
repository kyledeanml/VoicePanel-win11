# VoicePanel Windows 11 Uninstaller

$ErrorActionPreference = "SilentlyContinue"

$InstallDir = Join-Path $env:LOCALAPPDATA "Programs\VoicePanel"
$StartMenuLnk = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\VoicePanel.lnk"
$DesktopLnk = Join-Path ([Environment]::GetFolderPath("Desktop")) "VoicePanel.lnk"

Get-Process -Name "VoicePanel" -ErrorAction SilentlyContinue | Stop-Process -Force

foreach ($lnk in @($StartMenuLnk, $DesktopLnk)) {
    if (Test-Path $lnk) { Remove-Item -Path $lnk -Force }
}

foreach ($reg in @(
    "HKCU:\Software\Classes\.vpanel",
    "HKCU:\Software\Classes\VoicePanel.vpanel",
    "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\VoicePanel"
)) {
    if (Test-Path $reg) { Remove-Item -Path $reg -Recurse -Force }
}

if (Test-Path $InstallDir) {
    Remove-Item -Path $InstallDir -Recurse -Force
}

Write-Host "VoicePanel has been uninstalled cleanly." -ForegroundColor Green
