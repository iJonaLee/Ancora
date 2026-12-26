#ifndef AppVersion
#define AppVersion "1.0.0"
#endif

[Setup]
AppId={{DD850A85-1212-4583-A2FA-49E94F103CED}
AppName=Âncora
AppVersion={#AppVersion}
DefaultDirName={autopf}\Ancora
DefaultGroupName=Âncora
PrivilegesRequired=lowest
OutputBaseFilename=Ancora-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\Ancora.exe
#ifexist "ancora.ico"
SetupIconFile=ancora.ico
#endif

[Languages]
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "Criar atalho na área de trabalho"; Flags: unchecked

[Files]
Source: "dist\Ancora\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Âncora"; Filename: "{app}\Ancora.exe"
Name: "{autodesktop}\Âncora"; Filename: "{app}\Ancora.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Ancora.exe"; Description: "Abrir o Âncora"; Flags: nowait postinstall skipifsilent
