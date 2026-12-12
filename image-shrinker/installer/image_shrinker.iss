#ifndef AppVersion
  #error AppVersion must be supplied by scripts/build.ps1.
#endif
#ifndef BuildDir
  #error BuildDir must be supplied by scripts/build.ps1.
#endif

#define AppTitle "이미지 용량 줄이기"
#define AppExe "image-shrinker.exe"

[Setup]
AppId={{F8F7B9E6-1D9C-4A5C-AB4E-7B87C31A9D22}
AppName={#AppTitle}
AppVersion={#AppVersion}
VersionInfoVersion={#AppVersion}
DefaultDirName={localappdata}\Programs\image-shrinker
DefaultGroupName={#AppTitle}
DisableProgramGroupPage=yes
AllowNoIcons=yes
OutputBaseFilename=image-shrinker-setup-{#AppVersion}
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={app}\{#AppExe}
WizardStyle=modern
Compression=lzma2
SolidCompression=yes

[Languages]
Name: "korean"; MessagesFile: "compiler:Languages\Korean.isl"

[Tasks]
Name: "desktopicon"; Description: "바탕 화면에 바로가기 만들기"; Flags: unchecked

[Files]
Source: "{#BuildDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppTitle}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"
Name: "{autodesktop}\{#AppTitle}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "{#AppTitle} 실행"; Flags: nowait postinstall skipifsilent unchecked
