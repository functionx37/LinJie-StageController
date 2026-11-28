Unicode true
!include "LogicLib.nsh"
!include "FileFunc.nsh"
!include "x64.nsh"
!include "WinVer.nsh"

!ifndef APP_VERSION
  !error "APP_VERSION is required"
!endif
!define APP_NAME "临界舞台中控"
!define APP_EXE "LinJie-StageController.exe"
!define APP_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\LinJie.StageController"
!define STALE_REGISTRATION 25

Name "${APP_NAME} ${APP_VERSION}"
OutFile "${OUTPUT_FILE}"
InstallDir "$LOCALAPPDATA\Programs\LinJie-StageController"
InstallDirRegKey HKCU "${APP_KEY}" "InstallLocation"
RequestExecutionLevel user
SetCompressor /SOLID zlib
SetDatablockOptimize on
; SetupUI verifies the embedded SHA-256 footer when installation starts.
CRCCheck off
ReserveFile "${SETUP_UI}"
VIProductVersion "${APP_VERSION}.0"
VIAddVersionKey /LANG=2052 "ProductName" "${APP_NAME}"
VIAddVersionKey /LANG=2052 "ProductVersion" "${APP_VERSION}"
VIAddVersionKey /LANG=2052 "FileVersion" "${APP_VERSION}"
VIAddVersionKey /LANG=2052 "FileDescription" "${APP_NAME}安装程序"
VIAddVersionKey /LANG=2052 "LegalCopyright" "LinJie"

Icon "${BRAND_ICON}"
UninstallIcon "${BRAND_ICON}"
LoadLanguageFile "${NSISDIR}\Contrib\Language files\SimpChinese.nlf"
Page instfiles
UninstPage instfiles

!macro SetupError message code
  MessageBox MB_ICONSTOP|MB_OK "${message}" /SD IDOK
  SetErrorLevel ${code}
  Quit
!macroend

!macro ExtractSetupUI
  InitPluginsDir
  SetOutPath "$PLUGINSDIR"
  File /oname=SetupUI.exe "${SETUP_UI}"
!macroend

!macro RunSetupUI mode backend desktop
  !insertmacro ExtractSetupUI
  ClearErrors
  ExecWait '"$PLUGINSDIR\SetupUI.exe" "${mode}" "${backend}" "$INSTDIR\." ${desktop}' $0
  ${If} ${Errors}
  ${OrIf} $0 == 14
    !insertmacro SetupError "无法打开${APP_NAME}安装界面。" 14
  ${EndIf}
  SetErrorLevel $0
  Quit
!macroend

Var createDesktop
Var launchAfterInstall
Var installMutex
Var prepareResult
Var upgradeResult

Function .onInit
  ${IfNot} ${RunningX64}
    !insertmacro SetupError "需要 64 位 Windows。" 10
  ${EndIf}
  ${IfNot} ${AtLeastWin10}
    !insertmacro SetupError "需要 Windows 10 或更新版本。" 10
  ${EndIf}
  SetRegView 64
  ClearErrors
  ReadRegDWORD $createDesktop HKCU "${APP_KEY}" "DesktopShortcut"
  ${If} ${Errors}
    StrCpy $createDesktop 1
  ${EndIf}
  ${GetParameters} $0
  ${GetOptions} $0 "/DESKTOP=" $1
  ${If} $1 == "0"
  ${OrIf} $1 == "1"
    StrCpy $createDesktop $1
  ${EndIf}
  StrCpy $launchAfterInstall 0
  ${GetOptions} $0 "/LAUNCH=" $1
  ${If} $1 == "1"
    StrCpy $launchAfterInstall 1
  ${EndIf}
  ${IfNot} ${Silent}
    !insertmacro RunSetupUI "install" "$EXEPATH" "$createDesktop"
  ${EndIf}
FunctionEnd

Function ValidateDirectory
  ; 规范化之后再检查磁盘根目录，并验证目录可写。
  StrCpy $3 "$INSTDIR"
  CreateDirectory "$3"
  GetFullPathName $4 "$3"
  ${If} $4 == ""
    !insertmacro SetupError "无法创建安装目录，请选择其他可写位置。" 12
  ${EndIf}
  StrCpy $INSTDIR $4
  ${GetRoot} "$INSTDIR" $0
  ${If} $INSTDIR == $0
  ${OrIf} $INSTDIR == "$0\"
    !insertmacro SetupError "请选择一个单独的软件文件夹，不能安装到磁盘根目录。" 12
  ${EndIf}
  ClearErrors
  GetTempFileName $0 "$INSTDIR"
  ${If} ${Errors}
    !insertmacro SetupError "此位置不可写，请选择其他安装目录。" 12
  ${EndIf}
  Delete "$0"
FunctionEnd

Function un.onInit
  SetShellVarContext current
  SetRegView 64
  ReadRegStr $0 HKCU "${APP_KEY}" "InstallLocation"
  GetFullPathName $2 "$0"
  GetFullPathName $1 "$INSTDIR"
  ${If} $0 == ""
  ${OrIf} $2 != $1
    !insertmacro SetupError "安装位置不匹配。请从 Windows 已安装应用列表中卸载。" 13
  ${EndIf}
  ${IfNot} ${Silent}
    !insertmacro RunSetupUI "uninstall" "$INSTDIR\uninstall.exe" "0"
  ${EndIf}
  FindWindow $0 "" "临界 · Stage Controller"
  ${If} $0 != 0
    !insertmacro SetupError "请先退出临界舞台中控，再卸载。" 11
  ${EndIf}
FunctionEnd

Section "Install"
  System::Call 'kernel32::CreateMutexW(p 0, i 0, w "Local\LinJie.StageController.Install") p.s ?e'
  Pop $0
  Pop $installMutex
  ${If} $installMutex == 0
  ${OrIf} $0 == 183
    !insertmacro SetupError "另一个安装程序正在运行。" 20
  ${EndIf}
  !insertmacro ExtractSetupUI
  ClearErrors
  ExecWait '"$PLUGINSDIR\SetupUI.exe" verify "$EXEPATH"' $0
  ${If} ${Errors}
  ${OrIf} $0 != 0
    !insertmacro SetupError "安装包完整性校验失败，请重新获取安装包。" 21
  ${EndIf}
  Call ValidateDirectory
  ClearErrors
  ExecWait '"$PLUGINSDIR\SetupUI.exe" prepare "${APP_VERSION}" "$INSTDIR\."' $prepareResult
  ${If} ${Errors}
    !insertmacro SetupError "无法检查旧版本。" 14
  ${EndIf}
  ${If} $prepareResult != 0
  ${AndIf} $prepareResult != ${STALE_REGISTRATION}
    SetErrorLevel $prepareResult
    Quit
  ${EndIf}
  SetShellVarContext current
  SetRegView 64
  SetOutPath "$INSTDIR"
  SetOverwrite on
  ClearErrors
  File "${PAYLOAD}\${APP_EXE}"
  File "${PAYLOAD}\README.md"
  File "${PAYLOAD}\LICENSE"
  File "${PAYLOAD}\THIRD_PARTY_NOTICES.md"
  SetOutPath "$INSTDIR\_internal"
  File /r "${PAYLOAD}\_internal\*"
  SetOutPath "$INSTDIR\docs"
  File /r "${PAYLOAD}\docs\*"
  SetOutPath "$INSTDIR\licenses"
  File /r "${PAYLOAD}\licenses\*"
  SetOutPath "$INSTDIR"
  ${If} ${Errors}
    !insertmacro SetupError "无法写入程序文件。" 14
  ${EndIf}
  StrCpy $upgradeResult 0
  ${If} $prepareResult != ${STALE_REGISTRATION}
    ClearErrors
    ExecWait '"$PLUGINSDIR\SetupUI.exe" complete-upgrade "${APP_VERSION}" "$INSTDIR\."' $upgradeResult
    ${If} ${Errors}
      !insertmacro SetupError "无法完成旧版升级。" 19
    ${EndIf}
    ${If} $upgradeResult != 0
    ${AndIf} $upgradeResult != 24
      SetErrorLevel $upgradeResult
      Quit
    ${EndIf}
  ${EndIf}
  ClearErrors
  CreateDirectory "$INSTDIR\data"
  WriteUninstaller "$INSTDIR\uninstall.exe"
  ${If} ${Errors}
    !insertmacro SetupError "无法写入程序文件。" 14
  ${EndIf}
  ReadRegDWORD $0 HKCU "${APP_KEY}" "DesktopShortcut"
  ${If} $0 == 1
    Delete "$DESKTOP\${APP_NAME}.lnk"
  ${EndIf}
  ClearErrors
  CreateDirectory "$SMPROGRAMS\${APP_NAME}"
  CreateShortcut "$SMPROGRAMS\${APP_NAME}\${APP_NAME}.lnk" "$INSTDIR\${APP_EXE}"
  CreateShortcut "$SMPROGRAMS\${APP_NAME}\卸载.lnk" "$INSTDIR\uninstall.exe"
  ${If} $createDesktop == 1
    CreateShortcut "$DESKTOP\${APP_NAME}.lnk" "$INSTDIR\${APP_EXE}"
  ${EndIf}
  ${If} ${Errors}
    !insertmacro SetupError "无法创建快捷方式。" 15
  ${EndIf}
  WriteRegStr HKCU "${APP_KEY}" "DisplayName" "${APP_NAME}"
  WriteRegStr HKCU "${APP_KEY}" "DisplayVersion" "${APP_VERSION}"
  WriteRegStr HKCU "${APP_KEY}" "Publisher" "LinJie"
  WriteRegStr HKCU "${APP_KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${APP_KEY}" "DisplayIcon" "$INSTDIR\${APP_EXE}"
  WriteRegStr HKCU "${APP_KEY}" "UninstallString" '"$INSTDIR\uninstall.exe"'
  WriteRegStr HKCU "${APP_KEY}" "QuietUninstallString" '"$INSTDIR\uninstall.exe" /S'
  WriteRegDWORD HKCU "${APP_KEY}" "EstimatedSize" ${INSTALL_SIZE}
  WriteRegDWORD HKCU "${APP_KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${APP_KEY}" "NoRepair" 1
  WriteRegDWORD HKCU "${APP_KEY}" "DesktopShortcut" $createDesktop
  ${If} ${Errors}
    !insertmacro SetupError "无法写入安装记录。" 16
  ${EndIf}
  ${If} $launchAfterInstall == 1
    ClearErrors
    Exec '"$INSTDIR\${APP_EXE}"'
    ${If} ${Errors}
      SetErrorLevel 18
    ${EndIf}
  ${EndIf}
  ${If} $upgradeResult == 24
    SetErrorLevel 24
  ${EndIf}
SectionEnd

Section "Uninstall"
  SetShellVarContext current
  SetRegView 64
  ReadRegDWORD $0 HKCU "${APP_KEY}" "DesktopShortcut"
  ${If} $0 == 1
    Delete "$DESKTOP\${APP_NAME}.lnk"
  ${EndIf}
  Delete "$SMPROGRAMS\${APP_NAME}\${APP_NAME}.lnk"
  Delete "$SMPROGRAMS\${APP_NAME}\卸载.lnk"
  RMDir "$SMPROGRAMS\${APP_NAME}"
  Delete "$INSTDIR\${APP_EXE}"
  Delete "$INSTDIR\README.md"
  Delete "$INSTDIR\LICENSE"
  Delete "$INSTDIR\THIRD_PARTY_NOTICES.md"
  RMDir /r "$INSTDIR\_internal"
  RMDir /r "$INSTDIR\docs"
  RMDir /r "$INSTDIR\licenses"
  ${If} ${FileExists} "$INSTDIR\${APP_EXE}"
  ${OrIf} ${FileExists} "$INSTDIR\_internal\*.*"
  ${OrIf} ${FileExists} "$INSTDIR\docs\*.*"
  ${OrIf} ${FileExists} "$INSTDIR\licenses\*.*"
    !insertmacro SetupError "无法移除程序文件。" 14
  ${EndIf}
  Delete "$INSTDIR\uninstall.exe"
  ${If} ${FileExists} "$INSTDIR\uninstall.exe"
    !insertmacro SetupError "无法移除卸载程序。" 14
  ${EndIf}
  ClearErrors
  DeleteRegKey HKCU "${APP_KEY}"
  ${If} ${Errors}
    !insertmacro SetupError "无法移除安装记录。" 14
  ${EndIf}
  ; 不递归删除安装根目录，始终保留用户的 data 文件夹。
  RMDir "$INSTDIR"
SectionEnd
