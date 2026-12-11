#define MyAppPublisher "YaKo"
#if GetEnv("SOE_PREVIEW") == "1"
#define MyAppName "SOE Stream Optimization Engine Preview"
#define MyAppExeName "SOE.exe"
#else
#define MyAppName "SOE Stream Optimization Engine"
#define MyAppExeName "SOE-Updater.exe"
#endif
#define MyAppVersion GetEnv("SOE_VERSION")

[Setup]
#if GetEnv("SOE_PREVIEW") == "1"
AppId={{D6BA1397-7220-4B2A-BFE7-B4BF51E3E4AB}}
#else
AppId={{9DCA8D6B-72DB-4C1C-89BE-1B0E0C43FA71}}
#endif
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
#if GetEnv("SOE_PREVIEW") == "1"
DefaultDirName={localappdata}\Programs\YaKo\SOE Preview
#else
DefaultDirName={localappdata}\Programs\YaKo\SOE
#endif
DefaultGroupName=YaKo\{#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
#if GetEnv("SOE_PREVIEW") == "1"
OutputBaseFilename=SOE-Preview-Setup
#else
OutputBaseFilename=SOE-Setup
#endif
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
SetupIconFile=..\dist\SOE.ico
UninstallDisplayIcon={app}\SOE.exe
CloseApplications=yes
RestartApplications=no
ArchitecturesInstallIn64BitMode=x64
ArchitecturesAllowed=x64

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional shortcuts:"; Flags: unchecked

[Files]
Source: "..\dist\SOE.exe"; DestDir: "{app}"; Flags: ignoreversion
#if GetEnv("SOE_PREVIEW") == "1"
Source: "..\dist\SOE-preview.txt"; DestDir: "{app}"; Flags: ignoreversion
#else
Source: "..\dist\SOE-Updater.exe"; DestDir: "{app}"; Flags: ignoreversion onlyifdoesntexist
#endif
Source: "..\dist\SOE-release.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\dist\tools\yt-dlp.exe"; DestDir: "{app}\tools"; Flags: ignoreversion
Source: "..\dist\tools\deno.exe"; DestDir: "{app}\tools"; Flags: ignoreversion
Source: "..\dist\tools\ffmpeg\*"; DestDir: "{app}\tools\ffmpeg"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\THIRD_PARTY_NOTICES.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\YaKo\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\SOE.exe"; WorkingDir: "{app}"
Name: "{autoprograms}\YaKo\{#MyAppName} (No update check)"; Filename: "{app}\SOE.exe"; IconFilename: "{app}\SOE.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\SOE.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch {#MyAppName}"; WorkingDir: "{app}"; Flags: nowait postinstall skipifsilent
