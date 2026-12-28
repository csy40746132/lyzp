!include "MUI2.nsh"
!include "FileFunc.nsh"
!include "LogicLib.nsh"
!include "nsDialogs.nsh"

Unicode true
SetCompressor /SOLID lzma
SetCompressorDictSize 64
RequestExecutionLevel user

!define APPNAME "流云族谱"
!define APPVERSION "2.43"
!define APPEXE "流云族谱.exe"
!define APPGUID "LyzpFamilyTree"

Name "${APPNAME} V${APPVERSION}"
OutFile "..\发布包\流云族谱_V2.43_安装包.exe"
InstallDir "D:\liuyunsoft\lyzp"
Icon "流云族谱.ico"
UninstallIcon "流云族谱.ico"
BrandingText "流云族谱 · 族谱编纂系统"

VIProductVersion "2.43.0.0"
VIAddVersionKey /LANG=2052 "ProductName" "流云族谱"
VIAddVersionKey /LANG=2052 "FileDescription" "流云族谱 V2.43 安装程序"
VIAddVersionKey /LANG=2052 "FileVersion" "2.43.0.0"
VIAddVersionKey /LANG=2052 "ProductVersion" "2.43"
VIAddVersionKey /LANG=2052 "LegalCopyright" "流云族谱"

!define MUI_ABORTWARNING
!define MUI_ICON "流云族谱.ico"
!define MUI_UNICON "流云族谱.ico"
!define MUI_WELCOMEPAGE_TITLE "欢迎安装 流云族谱 V${APPVERSION}"
!define MUI_WELCOMEPAGE_TEXT "本安装向导将分步完成：选择附加选项、指定安装位置、核对安装信息、写入程序文件。$\r$\n$\r$\n每一步都需要您点击“下一步”确认；在写入文件前，还必须勾选确认项才能继续。$\r$\n$\r$\n安装包不含浏览器运行环境和任何族谱数据，首次使用为空谱；您的系统设置与备份保存在安装目录下的 bak，升级安装不会删除该目录。"

!define MUI_COMPONENTSPAGE_SMALLDESC
!define MUI_DIRECTORYPAGE_TEXT_TOP "请选择流云族谱的安装位置。默认安装到 D:\liuyunsoft\lyzp，也可以点击“浏览”选择其他文件夹。"
!define MUI_DIRECTORYPAGE_TEXT_DESTINATION "安装位置"

!define MUI_FINISHPAGE_RUN "$INSTDIR\${APPEXE}"
!define MUI_FINISHPAGE_RUN_TEXT "安装完成后启动 流云族谱 V${APPVERSION}"
!define MUI_FINISHPAGE_RUN_NOTCHECKED
!define MUI_FINISHPAGE_TEXT "安装已完成，您已逐项确认安装选项、安装位置和最终安装信息。$\r$\n$\r$\n安装目录：$INSTDIR$\r$\n系统设置与备份：$INSTDIR\bak$\r$\n快捷方式按您在“附加选项”中的选择创建。$\r$\n首次启动会调用系统已安装的 Edge 或 Chrome，不随包携带浏览器。$\r$\n安装包不包含任何族谱数据，首次使用为空谱；升级或卸载都不会删除 bak 内的设置与备份。"

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_DIRECTORY
Page custom ConfirmPageCreate ConfirmPageLeave
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH

!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES

!insertmacro MUI_LANGUAGE "SimpChinese"

Var ConfirmCheck
Var ConfirmInfo

Function .onInit
  SetShellVarContext current
  ; 强制分步向导：检测到 /S 静默参数时直接拒绝，避免无确认安装
  ${If} ${Silent}
    MessageBox MB_OK|MB_ICONSTOP "流云族谱安装程序不支持静默安装。请按向导逐步确认安装选项、安装位置和安装信息后再继续。" IDOK
    Abort
  ${EndIf}
FunctionEnd

Function ConfirmToggle
  ${NSD_GetState} $ConfirmCheck $0
  GetDlgItem $1 $HWNDPARENT 1
  ${If} $0 == ${BST_CHECKED}
    EnableWindow $1 1
  ${Else}
    EnableWindow $1 0
  ${EndIf}
FunctionEnd

Function ConfirmPageCreate
  !insertmacro MUI_HEADER_TEXT "确认安装" "请核对安装位置与附加选项，勾选确认后才能开始安装。"
  nsDialogs::Create 1018
  Pop $0
  ${If} $0 == error
    Abort
  ${EndIf}

  ${NSD_CreateLabel} 0 0 100% 22u "即将安装 流云族谱 V${APPVERSION}。请最后核对以下信息："
  Pop $0

  ${NSD_CreateLabel} 0 24u 100% 54u ""
  Pop $ConfirmInfo
  StrCpy $2 "安装位置：$INSTDIR$\r$\n"
  StrCpy $3 "快捷方式："
  ${If} ${SectionIsSelected} 1
    StrCpy $3 "$3 桌面"
  ${EndIf}
  ${If} ${SectionIsSelected} 2
    StrCpy $3 "$3 开始菜单"
  ${EndIf}
  ${If} ${SectionIsSelected} 1
    StrCpy $3 "$3$\r$\n"
  ${ElseIf} ${SectionIsSelected} 2
    StrCpy $3 "$3$\r$\n"
  ${Else}
    StrCpy $3 "$3 不创建$\r$\n"
  ${EndIf}
  StrCpy $3 "$3安装完成后默认不自动启动，可在最后一页勾选启动。$\r$\n升级安装只替换程序文件，不会删除 bak 内的设置与备份。"
  ${NSD_SetText} $ConfirmInfo "$2$3"

  ${NSD_CreateCheckbox} 0 86u 100% 12u "我已核对安装位置和附加选项，同意开始安装"
  Pop $ConfirmCheck
  ${NSD_OnClick} $ConfirmCheck ConfirmToggle

  GetDlgItem $0 $HWNDPARENT 1
  EnableWindow $0 0
  nsDialogs::Show
FunctionEnd

Function ConfirmPageLeave
  ${NSD_GetState} $ConfirmCheck $0
  ${If} $0 != ${BST_CHECKED}
    MessageBox MB_ICONEXCLAMATION|MB_OK "请先勾选“我已核对安装位置和附加选项，同意开始安装”，再点击“安装”。"
    Abort
  ${EndIf}
FunctionEnd

Section "!流云族谱主程序（必需）" SEC01
  SetShellVarContext current
  SetOutPath "$INSTDIR"
  ; 升级安装时清理旧版随包浏览器，避免继续占用约 450MB
  RMDir /r "$INSTDIR\runtime"
  ; V2.38 起改用系统字体，清理 V2.38 及以前随包分发的字体（约 26MB）
  RMDir /r "$INSTDIR\fonts"
  File /r "stage\*.*"

  CreateDirectory "$INSTDIR\photos"
  CreateDirectory "$INSTDIR\bak"
  CreateDirectory "$INSTDIR\bak\UserData"
  CreateDirectory "$INSTDIR\bak\备份"

  WriteRegStr HKCU "Software\流云族谱" "InstallDir" "$INSTDIR"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APPGUID}" "DisplayName" "流云族谱 V${APPVERSION}"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APPGUID}" "DisplayVersion" "${APPVERSION}"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APPGUID}" "Publisher" "流云族谱"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APPGUID}" "DisplayIcon" "$INSTDIR\流云族谱.ico"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APPGUID}" "UninstallString" '"$INSTDIR\卸载流云族谱.exe"'
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APPGUID}" "QuietUninstallString" '"$INSTDIR\卸载流云族谱.exe" /S'
  WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APPGUID}" "NoModify" 1
  WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APPGUID}" "NoRepair" 1

  WriteUninstaller "$INSTDIR\卸载流云族谱.exe"
SectionEnd

Section "创建桌面快捷方式" SEC02
  SetShellVarContext current
  CreateShortCut "$DESKTOP\流云族谱.lnk" "$INSTDIR\${APPEXE}" "" "$INSTDIR\流云族谱.ico" 0 SW_SHOWNORMAL "" "流云族谱 V${APPVERSION}"
SectionEnd

Section "创建开始菜单快捷方式" SEC03
  SetShellVarContext current
  CreateShortCut "$SMPROGRAMS\流云族谱.lnk" "$INSTDIR\${APPEXE}" "" "$INSTDIR\流云族谱.ico" 0 SW_SHOWNORMAL "" "流云族谱 V${APPVERSION}"
SectionEnd

!insertmacro MUI_FUNCTION_DESCRIPTION_BEGIN
  !insertmacro MUI_DESCRIPTION_TEXT ${SEC01} "安装流云族谱主程序、图标与卸载程序（必需）。升级安装会清理旧版 runtime，不改动族谱数据。"
  !insertmacro MUI_DESCRIPTION_TEXT ${SEC02} "在桌面创建“流云族谱”快捷方式，使用软件默认图标。"
  !insertmacro MUI_DESCRIPTION_TEXT ${SEC03} "在开始菜单创建“流云族谱”快捷方式，使用软件默认图标。"
!insertmacro MUI_FUNCTION_DESCRIPTION_END

Section "Uninstall"
  SetShellVarContext current
  Delete "$DESKTOP\流云族谱.lnk"
  Delete "$SMPROGRAMS\流云族谱.lnk"
  DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APPGUID}"
  DeleteRegKey HKCU "Software\流云族谱"

  RMDir /r "$INSTDIR\runtime"
  RMDir /r "$INSTDIR\fonts"
  RMDir "$INSTDIR\photos"
  Delete "$INSTDIR\流云族谱.html"
  Delete "$INSTDIR\流云族谱.exe"
  Delete "$INSTDIR\流云族谱.ico"
  Delete "$INSTDIR\卸载流云族谱.exe"
  ; bak 内是系统设置与备份，卸载时保留；目录非空时最后一行不会删除安装目录
  RMDir "$INSTDIR"
SectionEnd

