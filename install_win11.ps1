# VoicePanel Windows 11 Installer (Per-User, No Admin Required)
# Installs VoicePanel.exe to %LOCALAPPDATA%\Programs\VoicePanel,
# creates Start Menu & Desktop shortcuts, associates .vpanel files,
# and registers VoicePanel in Windows 11 Settings -> Apps -> Installed apps.

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$DistDir = Join-Path $ScriptDir "dist\VoicePanel"
$InstallDir = Join-Path $env:LOCALAPPDATA "Programs\VoicePanel"
$ExePath = Join-Path $InstallDir "VoicePanel.exe"
$Version = "1.0.0"

if (-not (Test-Path (Join-Path $DistDir "VoicePanel.exe"))) {
    Write-Error "Build not found at $DistDir. Run build_win11.ps1 or PyInstaller first."
    exit 1
}

Write-Host "Installing VoicePanel $Version to $InstallDir..." -ForegroundColor Cyan
New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null

$ExistingInternal = Join-Path $InstallDir "_internal"
if (Test-Path $ExistingInternal) {
    Remove-Item -Path $ExistingInternal -Recurse -Force
}
Copy-Item -Path (Join-Path $DistDir "*") -Destination $InstallDir -Recurse -Force

$UninstallSrc = Join-Path $ScriptDir "uninstall_win11.ps1"
$UninstallDst = Join-Path $InstallDir "uninstall_win11.ps1"
if (Test-Path $UninstallSrc) {
    Copy-Item -Path $UninstallSrc -Destination $UninstallDst -Force
}

$IconPath = Join-Path $InstallDir "_internal\voicepanel.ico"
if (-not (Test-Path $IconPath)) {
    $IconPath = $ExePath
}

$WshShell = New-Object -ComObject WScript.Shell

# Start Menu Shortcut
$StartMenuDir = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs"
$StartMenuLnk = Join-Path $StartMenuDir "VoicePanel.lnk"
$sc1 = $WshShell.CreateShortcut($StartMenuLnk)
$sc1.TargetPath = $ExePath
$sc1.WorkingDirectory = $InstallDir
$sc1.IconLocation = "$IconPath,0"
$sc1.Description = "VoicePanel — 4-Track Audio Editor & Microphone Studio"
$sc1.Save()
Write-Host "[+] Created Start Menu shortcut: $StartMenuLnk" -ForegroundColor Green

# Desktop Shortcut
$DesktopDir = [Environment]::GetFolderPath("Desktop")
$DesktopLnk = Join-Path $DesktopDir "VoicePanel.lnk"
$sc2 = $WshShell.CreateShortcut($DesktopLnk)
$sc2.TargetPath = $ExePath
$sc2.WorkingDirectory = $InstallDir
$sc2.IconLocation = "$IconPath,0"
$sc2.Description = "VoicePanel — 4-Track Audio Editor & Microphone Studio"
$sc2.Save()
Write-Host "[+] Created Desktop shortcut: $DesktopLnk" -ForegroundColor Green

# Register .vpanel file association under HKCU (no UAC required)
$ProgId = "VoicePanel.vpanel"
New-Item -Path "HKCU:\Software\Classes\.vpanel" -Force | Out-Null
Set-ItemProperty -Path "HKCU:\Software\Classes\.vpanel" -Name "(Default)" -Value $ProgId
New-Item -Path "HKCU:\Software\Classes\$ProgId" -Force | Out-Null
Set-ItemProperty -Path "HKCU:\Software\Classes\$ProgId" -Name "(Default)" -Value "VoicePanel 4-Track Session"
New-Item -Path "HKCU:\Software\Classes\$ProgId\DefaultIcon" -Force | Out-Null
Set-ItemProperty -Path "HKCU:\Software\Classes\$ProgId\DefaultIcon" -Name "(Default)" -Value "`"$IconPath`",0"
New-Item -Path "HKCU:\Software\Classes\$ProgId\shell\open\command" -Force | Out-Null
Set-ItemProperty -Path "HKCU:\Software\Classes\$ProgId\shell\open\command" -Name "(Default)" -Value "`"$ExePath`" `"%1`""
Write-Host "[+] Registered .vpanel file association" -ForegroundColor Green

# Register in Windows 11 Settings -> Apps -> Installed apps
$UninstallReg = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\VoicePanel"
$SizeKB = [int]((Get-ChildItem -Path $InstallDir -Recurse -File | Measure-Object -Property Length -Sum).Sum / 1024)
New-Item -Path $UninstallReg -Force | Out-Null
Set-ItemProperty -Path $UninstallReg -Name "DisplayName" -Value "VoicePanel"
Set-ItemProperty -Path $UninstallReg -Name "DisplayVersion" -Value $Version
Set-ItemProperty -Path $UninstallReg -Name "Publisher" -Value "kyledeanml"
Set-ItemProperty -Path $UninstallReg -Name "URLInfoAbout" -Value "https://github.com/kyledeanml/VoicePanel-win11"
Set-ItemProperty -Path $UninstallReg -Name "InstallLocation" -Value $InstallDir
Set-ItemProperty -Path $UninstallReg -Name "DisplayIcon" -Value "`"$ExePath`",0"
Set-ItemProperty -Path $UninstallReg -Name "EstimatedSize" -Type DWord -Value $SizeKB
Set-ItemProperty -Path $UninstallReg -Name "NoModify" -Type DWord -Value 1
Set-ItemProperty -Path $UninstallReg -Name "NoRepair" -Type DWord -Value 1
Set-ItemProperty -Path $UninstallReg -Name "UninstallString" -Value "powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$UninstallDst`""
Write-Host "[+] Registered VoicePanel in Windows 11 Installed Apps" -ForegroundColor Green

Write-Host ""
Write-Host "VoicePanel for Windows 11 installation complete!" -ForegroundColor Cyan
Write-Host "Launch from Start Menu, Desktop, or: $ExePath"
