; Third Moon Linux Drive - one-click installer (NSIS 3).
; Build here: makensis installer.nsi  ->  "Third Moon Linux Drive Installer.exe"

Unicode true
!define APPNAME "Third Moon Linux Drive"
!define VERSION "1.0"
!define COMPANY "Third Moon Interactive"
!define UNINSTKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\ThirdMoonLinuxDrive"
!define PS '"$WINDIR\System32\WindowsPowerShell\v1.0\powershell.exe"'
!define PSARGS "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File"

Name "${APPNAME}"
OutFile "Third Moon Linux Drive Installer.exe"
InstallDir "$PROGRAMFILES64\${COMPANY}\Linux Drive"
RequestExecutionLevel admin
SetCompressor /SOLID lzma
BrandingText "${COMPANY}"
ShowInstDetails show

VIProductVersion "1.0.0.0"
VIAddVersionKey "ProductName" "${APPNAME}"
VIAddVersionKey "CompanyName" "${COMPANY}"
VIAddVersionKey "FileDescription" "${APPNAME} installer"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "LegalCopyright" "${COMPANY}"

!include "MUI2.nsh"
!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TITLE "${APPNAME}"
!define MUI_WELCOMEPAGE_TEXT "Gives your Debian (ext4) drive a drive letter in File Explorer, every time you log in - full read and write, using Windows' own Linux support (WSL).$\r$\n$\r$\nWhen setup finishes it will ask which Linux partition to use."
!define MUI_FINISHPAGE_TEXT "Done. Look for your Linux drive in File Explorer.$\r$\n$\r$\nStart menu > ${COMPANY} has: Mount now, Safely unmount, and Setup (to choose again)."
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

Section "Install"
  SetShellVarContext all
  SetOutPath "$INSTDIR"
  File "scripts\Common.ps1"
  File "scripts\Setup.ps1"
  File "scripts\Mount.ps1"
  File "scripts\Map.ps1"
  File "scripts\MountNow.ps1"
  File "scripts\Unmount.ps1"
  File "scripts\Uninstall.ps1"
  File "README.md"
  WriteUninstaller "$INSTDIR\Uninstall Linux Drive.exe"

  CreateDirectory "$SMPROGRAMS\${COMPANY}"
  CreateShortCut "$SMPROGRAMS\${COMPANY}\Linux Drive - Mount now.lnk" ${PS} '${PSARGS} "$INSTDIR\MountNow.ps1"' "$SYSDIR\imageres.dll" 30
  CreateShortCut "$SMPROGRAMS\${COMPANY}\Linux Drive - Safely unmount.lnk" ${PS} '${PSARGS} "$INSTDIR\Unmount.ps1"' "$SYSDIR\imageres.dll" 31
  CreateShortCut "$SMPROGRAMS\${COMPANY}\Linux Drive - Setup.lnk" ${PS} '${PSARGS} "$INSTDIR\Setup.ps1"' "$SYSDIR\imageres.dll" 109
  CreateShortCut "$SMPROGRAMS\${COMPANY}\Linux Drive - Log.lnk" "$WINDIR\notepad.exe" '"$APPDATA\${COMPANY}\Linux Drive\log.txt"'

  WriteRegStr HKLM "${UNINSTKEY}" "DisplayName" "${APPNAME}"
  WriteRegStr HKLM "${UNINSTKEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKLM "${UNINSTKEY}" "Publisher" "${COMPANY}"
  WriteRegStr HKLM "${UNINSTKEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKLM "${UNINSTKEY}" "UninstallString" '"$INSTDIR\Uninstall Linux Drive.exe"'
  WriteRegDWORD HKLM "${UNINSTKEY}" "NoModify" 1
  WriteRegDWORD HKLM "${UNINSTKEY}" "NoRepair" 1

  DetailPrint "Finding your Linux partitions..."
  ExecWait '${PS} -NoProfile -ExecutionPolicy Bypass -File "$INSTDIR\Setup.ps1"' $0
  DetailPrint "Setup finished (code $0). Details: ProgramData\${COMPANY}\Linux Drive\log.txt"
SectionEnd

Section "Uninstall"
  SetShellVarContext all
  ExecWait '${PS} -NoProfile -ExecutionPolicy Bypass -File "$INSTDIR\Uninstall.ps1"'
  Delete "$SMPROGRAMS\${COMPANY}\Linux Drive - *.lnk"
  RMDir "$SMPROGRAMS\${COMPANY}"
  Delete "$INSTDIR\*.ps1"
  Delete "$INSTDIR\README.md"
  Delete "$INSTDIR\Uninstall Linux Drive.exe"
  RMDir "$INSTDIR"
  RMDir "$PROGRAMFILES64\${COMPANY}"
  DeleteRegKey HKLM "${UNINSTKEY}"
SectionEnd
