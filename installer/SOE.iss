#define MyAppName "SOE Stream Optimization Engine"
#define MyAppPublisher "YaKo"
#define MyAppExeName "SOE-Updater.exe"
#define MyAppVersion GetEnv("SOE_VERSION")

[Setup]
AppId={{9DCA8D6B-72DB-4C1C-89BE-1B0E0C43FA71}}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\Programs\YaKo\SOE
DefaultGroupName=YaKo\SOE Stream Optimization Engine
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=SOE-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
SetupIconFile=..\\dist\\SOE.ico
UninstallDisplayIcon={app}\SOE.exe
CloseApplications=yes
RestartApplications=no
ArchitecturesInstallIn64BitMode=x64
ArchitecturesAllowed=x64

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional shortcuts:"; Flags: unchecked

[Files]
Source: "..\dist\SOE.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\dist\SOE-Updater.exe"; DestDir: "{app}"; Flags: ignoreversion onlyifdoesntexist
Source: "..\dist\SOE-release.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\dist\tools\yt-dlp.exe"; DestDir: "{app}\tools"; Flags: ignoreversion
Source: "..\dist\tools\deno.exe"; DestDir: "{app}\tools"; Flags: ignoreversion
Source: "..\dist\tools\ffmpeg\*"; DestDir: "{app}\tools\ffmpeg"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\THIRD_PARTY_NOTICES.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\YaKo\SOE Stream Optimization Engine"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\SOE.exe"; WorkingDir: "{app}"
Name: "{autoprograms}\YaKo\SOE Stream Optimization Engine (No update check)"; Filename: "{app}\SOE.exe"; IconFilename: "{app}\SOE.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\SOE Stream Optimization Engine"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\SOE.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch SOE Stream Optimization Engine"; WorkingDir: "{app}"; Flags: nowait postinstall skipifsilent
