; Inno Setup script for Atlas. Build: ISCC /DAppVersion=1.0.0 packaging\atlas.iss (after PyInstaller).
; Installs for the current user only (no admin), into %LOCALAPPDATA%\Programs\Atlas.
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{6E3C8B0A-4F7D-4C55-9D7B-2B1F5A0C9E41}
AppName=Atlas
AppVersion={#AppVersion}
AppPublisher=Atlas
DefaultDirName={localappdata}\Programs\Atlas
DefaultGroupName=Atlas
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=Atlas-Setup-{#AppVersion}
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\Atlas.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no

[Tasks]
Name: "desktopicon"; Description: "Create a desktop icon"; GroupDescription: "Shortcuts:"

[Files]
Source: "..\dist\Atlas\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Atlas"; Filename: "{app}\Atlas.exe"
Name: "{group}\Stop Atlas"; Filename: "{app}\Atlas.exe"; Parameters: "--stop"
Name: "{group}\Uninstall Atlas"; Filename: "{uninstallexe}"
Name: "{userdesktop}\Atlas"; Filename: "{app}\Atlas.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Atlas.exe"; Description: "Start Atlas now"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{app}\Atlas.exe"; Parameters: "--stop"; Flags: runhidden waituntilterminated; RunOnceId: "StopAtlas"

[Code]
// Before files are replaced, ask a running Atlas to stop so its files are not in use.
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
begin
  if FileExists(ExpandConstant('{app}\Atlas.exe')) then
    Exec(ExpandConstant('{app}\Atlas.exe'), '--stop', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Result := '';
end;
