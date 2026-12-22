#define MyAppName "TradeLog"
#define MyAppVersion "1.1.0"
#define MyAppPublisher "TradeLog"
#define MyAppExeName "TradeLog.exe"

[Setup]
AppId={{7ADE0610-0001-4B0E-9A1D-A0F1D9D26F4D}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\TradeLog
DefaultGroupName=TradeLog
DisableProgramGroupPage=yes
OutputDir=installer_output
OutputBaseFilename=TradeLog_Setup_{#MyAppVersion}
SetupIconFile=assets\tradelog.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
ArchitecturesInstallIn64BitMode=x64
PrivilegesRequired=lowest
ArchitecturesAllowed=x64
WizardStyle=modern
Compression=lzma2
SolidCompression=yes

[Languages]
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"

[Tasks]
Name: "desktopicon"; Description: "Masaustune kisayol olustur"; GroupDescription: "Ek kisayollar:"; Flags: unchecked

[Files]
Source: "dist\TradeLog\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\TradeLog"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\TradeLog"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "TradeLog'u baslat"; Flags: postinstall nowait skipifsilent

; Kullanici verileri %USERPROFILE%\TradeJournal altinda kalir.
; Kaldirma islemi bu veri klasorune dokunmaz.
