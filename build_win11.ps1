# Build VoicePanel Windows 11 Executable & Setup Installer
param(
    [switch]$SkipPip,
    [switch]$InstallLocal
)

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ScriptDir

if (-not $SkipPip) {
    Write-Host "[1/4] Ensuring Python Windows 11 dependencies..." -ForegroundColor Cyan
    python -m pip install -r requirements-win11.txt
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} else {
    Write-Host "[1/4] Skipping pip install (-SkipPip)." -ForegroundColor DarkCyan
}

Write-Host "[2/4] Generating high-DPI voicepanel.ico from voicepanel.svg..." -ForegroundColor Cyan
python -c "import sys; from PySide6.QtWidgets import QApplication; from voicepanel_win import export_ico_from_svg; app = QApplication(sys.argv); export_ico_from_svg('voicepanel.svg', 'voicepanel.ico')"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "[3/4] Building VoicePanel.exe with PyInstaller..." -ForegroundColor Cyan
python -m PyInstaller --noconfirm --clean VoicePanel.spec
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

# Build single-file Windows 11 Setup.exe installer if Inno Setup 6 is available
$IsccCandidates = @(
    (Get-Command iscc -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source -ErrorAction SilentlyContinue),
    "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    "C:\Program Files\Inno Setup 6\ISCC.exe",
    (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe")
) | Where-Object { $_ -and (Test-Path $_) }

if ($IsccCandidates.Count -gt 0) {
    $Iscc = $IsccCandidates[0]
    Write-Host "[4/4] Building Windows 11 Setup installer with Inno Setup ($Iscc)..." -ForegroundColor Cyan
    & $Iscc "VoicePanel.iss"
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    Write-Host "[+] Created installer: dist\installer\VoicePanel-Setup-1.0.0.exe" -ForegroundColor Green
} else {
    Write-Host "[4/4] Inno Setup 6 not found; skipping Setup.exe (install via: winget install JRSoftware.InnoSetup)." -ForegroundColor Yellow
}

if ($InstallLocal) {
    & (Join-Path $ScriptDir "install_win11.ps1")
}
