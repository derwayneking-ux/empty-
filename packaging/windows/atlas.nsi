; NSIS script for the Atlas Windows installer: the same install as atlas.iss (Inno Setup), for building on a
; Linux machine where Inno Setup isn't available (makensis runs natively on Linux). From the repository root:
;   makensis -DAppVersion=0.6.0 packaging/windows/atlas.nsi
; Installs for the current user only (no administrator rights needed), into the same folder as the Inno installer.
; Accepts Inno's silent switches too (/VERYSILENT, /SILENT), because Atlas's in-app updater passes those.

Unicode true
!ifndef AppVersion
  !define AppVersion "0.1.0"
!endif
!define UNINST "Software\Microsoft\Windows\CurrentVersion\Uninstall\AtlasNSIS"

Name "Atlas"
OutFile "..\..\dist\Atlas-Setup-${AppVersion}.exe"
InstallDir "$LOCALAPPDATA\Programs\Atlas"
RequestExecutionLevel user
SetCompressor /SOLID lzma
Icon "..\..\desktop\src-tauri\icons\icon.ico"
UninstallIcon "..\..\desktop\src-tauri\icons\icon.ico"
BrandingText "Atlas ${AppVersion}"
ShowInstDetails show

!include "MUI2.nsh"
!include "FileFunc.nsh"
!define MUI_ICON "..\..\desktop\src-tauri\icons\icon.ico"
!define MUI_UNICON "..\..\desktop\src-tauri\icons\icon.ico"
!define MUI_FINISHPAGE_RUN "$INSTDIR\Atlas.exe"
!define MUI_FINISHPAGE_RUN_TEXT "Open Atlas now"
!define MUI_FINISHPAGE_SHOWREADME "$INSTDIR\START-HERE.txt"
!define MUI_FINISHPAGE_SHOWREADME_TEXT "Show the Start here notes"
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

Function .onInit
  ${GetParameters} $0
  ClearErrors
  ${GetOptions} $0 "/VERYSILENT" $1
  IfErrors +2 0
  SetSilent silent
  ClearErrors
  ${GetOptions} $0 "/SILENT" $1
  IfErrors +2 0
  SetSilent silent
FunctionEnd

Section "Atlas" SecMain
  SectionIn RO
  ; Close a running Atlas first: --stop waits for it to exit and ends leftovers in its folder (see atlas.iss).
  IfFileExists "$INSTDIR\Atlas.exe" 0 +3
    DetailPrint "Closing Atlas so it can be updated..."
    ExecWait '"$INSTDIR\Atlas.exe" --stop' $0
  SetOutPath "$INSTDIR"
  File /r "..\..\dist\Atlas\*"
  File "START-HERE.txt"
  WriteUninstaller "$INSTDIR\Uninstall Atlas.exe"
  CreateDirectory "$SMPROGRAMS\Atlas"
  CreateShortcut "$SMPROGRAMS\Atlas\Atlas.lnk" "$INSTDIR\Atlas.exe"
  CreateShortcut "$SMPROGRAMS\Atlas\Stop Atlas.lnk" "$INSTDIR\Atlas.exe" "--stop" "$INSTDIR\Atlas.exe"
  CreateShortcut "$SMPROGRAMS\Atlas\Atlas settings file (advanced).lnk" "notepad.exe" '"$PROFILE\.atlas\atlas.env"'
  CreateShortcut "$SMPROGRAMS\Atlas\Start here.lnk" "$INSTDIR\START-HERE.txt"
  CreateShortcut "$SMPROGRAMS\Atlas\Uninstall Atlas.lnk" "$INSTDIR\Uninstall Atlas.exe"
  WriteRegStr HKCU "${UNINST}" "DisplayName" "Atlas"
  WriteRegStr HKCU "${UNINST}" "DisplayVersion" "${AppVersion}"
  WriteRegStr HKCU "${UNINST}" "Publisher" "Atlas"
  WriteRegStr HKCU "${UNINST}" "DisplayIcon" "$INSTDIR\Atlas.exe"
  WriteRegStr HKCU "${UNINST}" "UninstallString" '"$INSTDIR\Uninstall Atlas.exe"'
  WriteRegDWORD HKCU "${UNINST}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINST}" "NoRepair" 1
  ; After an in-app update (silent install), start Atlas again in the background where it was.
  IfSilent 0 +2
    Exec '"$INSTDIR\Atlas.exe" --background'
SectionEnd

Section "Put an Atlas icon on the desktop" SecDesktop
  CreateShortcut "$DESKTOP\Atlas.lnk" "$INSTDIR\Atlas.exe"
SectionEnd

Section /o "Keep Atlas running in the background (starts when I sign in)" SecAuto
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "Atlas" '"$INSTDIR\Atlas.exe" --background'
SectionEnd

Section "Uninstall"
  ExecWait '"$INSTDIR\Atlas.exe" --stop'
  DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "Atlas"
  DeleteRegKey HKCU "${UNINST}"
  Delete "$DESKTOP\Atlas.lnk"
  RMDir /r "$SMPROGRAMS\Atlas"
  RMDir /r "$INSTDIR"
SectionEnd
