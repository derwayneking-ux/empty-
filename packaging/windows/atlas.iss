; Inno Setup script for the Atlas Windows installer. Built in CI (.github/workflows/windows.yml):
;   iscc /DAppVersion=0.1.0 packaging\windows\atlas.iss
; Installs for the current user only (no administrator rights needed).

#ifndef AppVersion
  #define AppVersion "0.1.0"
#endif

[Setup]
AppId={{6F1B2C4E-8A3D-4B7E-9C21-A71A5F0E2D10}
AppName=Atlas
AppVersion={#AppVersion}
AppPublisher=Atlas
DefaultDirName={localappdata}\Programs\Atlas
DefaultGroupName=Atlas
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\..\dist
OutputBaseFilename=Atlas-Setup-{#AppVersion}
SetupIconFile=..\..\desktop\src-tauri\icons\icon.ico
UninstallDisplayIcon={app}\Atlas.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
; A step-by-step log in %TEMP% ("Setup Log <date>.txt"), so a stuck or failed update can be diagnosed.
SetupLogging=yes
; Before files are replaced, [Code] below runs the installed "Atlas.exe --stop", which asks Atlas to quit, waits for it,
; and ends anything still running from the Atlas folder (the browser driver's "Node.js JavaScript Runtime" was the one
; that kept upgrades from finishing). Windows' own close-applications step stays on as a second safety net.
CloseApplications=yes
CloseApplicationsFilter=*.exe,*.dll,*.pyd
RestartApplications=no

[Files]
Source: "..\..\dist\Atlas\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
Source: "..\..\packaging\windows\START-HERE.txt"; DestDir: "{app}"; Flags: isreadme

[Icons]
Name: "{group}\Atlas"; Filename: "{app}\Atlas.exe"
Name: "{group}\Stop Atlas"; Filename: "{app}\Atlas.exe"; Parameters: "--stop"; IconFilename: "{app}\Atlas.exe"
Name: "{group}\Atlas settings file (advanced)"; Filename: "notepad.exe"; Parameters: """{%USERPROFILE}\.atlas\atlas.env"""
Name: "{group}\Start here"; Filename: "{app}\START-HERE.txt"
Name: "{group}\Uninstall Atlas"; Filename: "{uninstallexe}"
Name: "{userdesktop}\Atlas"; Filename: "{app}\Atlas.exe"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Put an Atlas icon on the desktop"; GroupDescription: "Shortcuts:"
Name: "autostart"; Description: "Keep Atlas running in the background (starts when I sign in to Windows)"; GroupDescription: "Shortcuts:"

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "Atlas"; ValueData: """{app}\Atlas.exe"" --background"; Tasks: autostart; Flags: uninsdeletevalue

[UninstallRun]
Filename: "{app}\Atlas.exe"; Parameters: "--stop"; Flags: runhidden skipifdoesntexist; RunOnceId: "StopAtlas"

[Run]
Filename: "{app}\Atlas.exe"; Description: "Open Atlas now"; Flags: nowait postinstall skipifsilent
; After an in-app update (silent install), start Atlas again in the background where it was.
Filename: "{app}\Atlas.exe"; Parameters: "--background"; Flags: nowait; Check: WizardSilent

[Code]
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
  Exe: String;
begin
  Result := '';
  Exe := ExpandConstant('{app}\Atlas.exe');
  if FileExists(Exe) then
  begin
    WizardForm.StatusLabel.Caption := 'Closing Atlas so it can be updated...';
    // --stop waits until Atlas has really exited (up to about 30 seconds) and ends leftovers in its folder.
    Log('Asking the running Atlas to close: ' + Exe + ' --stop');
    if Exec(Exe, '--stop', '', SW_HIDE, ewWaitUntilTerminated, Code) then
      Log('Atlas --stop finished with code ' + IntToStr(Code))
    else
      Log('Atlas --stop could not be started: ' + SysErrorMessage(Code));
  end;
end;
