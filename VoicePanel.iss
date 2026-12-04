; Inno Setup 6 Script — VoicePanel Windows 11 Installer
; Builds a standalone VoicePanel-Setup-1.0.0.exe with per-user install (no UAC needed),
; Start Menu & optional Desktop shortcuts, .vpanel project file association,
; and clean Windows 11 Settings -> Apps -> Installed apps uninstaller.

#define MyAppName "VoicePanel"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "kyledeanml"
#define MyAppURL "https://github.com/kyledeanml/VoicePanel-win11"
#define MyAppExeName "VoicePanel.exe"
#define MyAppAssocName "VoicePanel 4-Track Session"
#define MyAppAssocExt ".vpanel"
#define MyAppAssocKey "VoicePanel.vpanel"

[Setup]
AppId={{9F4C2B7E-6B1A-4D8E-9C35-41F0A8E7D214}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}
DefaultDirName={localappdata}\Programs\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=dist\installer
OutputBaseFilename=VoicePanel-Setup-{#MyAppVersion}
SetupIconFile=voicepanel.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ChangesAssociations=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "associatevpanel"; Description: "Associate .vpanel 4-track project files with VoicePanel"; GroupDescription: "File Associations:"

[Files]
Source: "dist\VoicePanel\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\{#MyAppExeName}"; Comment: "4-Track Audio Editor & Microphone Studio"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\{#MyAppExeName}"; Comment: "4-Track Audio Editor & Microphone Studio"; Tasks: desktopicon

[Registry]
Root: HKA; Subkey: "Software\Classes\{#MyAppAssocExt}"; ValueType: string; ValueName: ""; ValueData: "{#MyAppAssocKey}"; Flags: uninsdeletevalue; Tasks: associatevpanel
Root: HKA; Subkey: "Software\Classes\{#MyAppAssocKey}"; ValueType: string; ValueName: ""; ValueData: "{#MyAppAssocName}"; Flags: uninsdeletekey; Tasks: associatevpanel
Root: HKA; Subkey: "Software\Classes\{#MyAppAssocKey}\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: """{app}\{#MyAppExeName}"",0"; Tasks: associatevpanel
Root: HKA; Subkey: "Software\Classes\{#MyAppAssocKey}\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#MyAppExeName}"" ""%1"""; Tasks: associatevpanel

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
