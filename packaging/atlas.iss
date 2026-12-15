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
; Atlas is asked to stop first (InitializeSetup below); if a copy is stuck, Setup closes it rather than giving up.
CloseApplications=force
RestartApplications=no

[Tasks]
Name: "desktopicon"; Description: "Create a desktop icon"; GroupDescription: "Shortcuts:"

[Files]
Source: "..\dist\Atlas\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Atlas"; Filename: "{app}\Atlas.exe"
Name: "{group}\Stop Atlas"; Filename: "{app}\Atlas.exe"; Parameters: "--stop"
Name: "{group}\Repair Atlas"; Filename: "{app}\Atlas.exe"; Parameters: "--repair"
Name: "{group}\Uninstall Atlas"; Filename: "{uninstallexe}"
Name: "{userdesktop}\Atlas"; Filename: "{app}\Atlas.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Atlas.exe"; Description: "Start Atlas now"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{app}\Atlas.exe"; Parameters: "--stop"; Flags: runhidden waituntilterminated; RunOnceId: "StopAtlas"

[Code]
// Ask a running Atlas to stop as soon as Setup starts, before Windows checks which files are in use, then wait until
// its program has really exited.
procedure StopAtlas(Exe: String);
var
  Code: Integer;
begin
  if FileExists(Exe) then begin
    // --stop returns once Atlas no longer answers; the pause lets its program finish exiting.
    Exec(Exe, '--stop', '', SW_HIDE, ewWaitUntilTerminated, Code);
    Sleep(2000);
  end;
end;

function InitializeSetup(): Boolean;
begin
  StopAtlas(ExpandConstant('{localappdata}\Programs\Atlas\Atlas.exe'));
  Result := True;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  StopAtlas(ExpandConstant('{app}\Atlas.exe'));  // in case it was installed somewhere else
  Result := '';
end;
