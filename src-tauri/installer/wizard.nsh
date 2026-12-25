; Keep Tauri's pages, upgrade detection, WebView2 checks and uninstall logic.
; Only load the artwork and native presentation in interactive mode.
!addplugindir "${TAURIDIR}\target\installer\i686-pc-windows-msvc\release"
!define MUI_CUSTOMFUNCTION_GUIINIT InkGui
!define MUI_CUSTOMFUNCTION_UNGUIINIT un.InkGui
!define MUI_TEXTCOLOR "13233F"
!define MUI_WELCOMEPAGE_TITLE "$(InkWelcome)"
!define MUI_WELCOMEPAGE_TEXT "$(InkVersion)"
!define MUI_DIRECTORYPAGE_TEXT_TOP "$(InkPath)"
!define MUI_DIRECTORYPAGE_TEXT_DESTINATION "$(InkFolder)"
!define MUI_FINISHPAGE_TITLE "$(InkDone)"
!define MUI_FINISHPAGE_TEXT "$(InkDoneText)"
!define MUI_INSTFILESPAGE_PROGRESSBAR "smooth"
!define MUI_DIRECTORYPAGE_BGCOLOR "FFFFFF"
!define MUI_DIRECTORYPAGE_TEXTCOLOR "13233F"

Caption "$(InkSetup)"
UninstallCaption "$(InkUninstall)"
LangString InkSetup 2052 "轻存 · LiteSave 安装"
LangString InkSetup 1033 "LiteSave Setup"
LangString InkUninstall 2052 "轻存 · LiteSave 卸载"
LangString InkUninstall 1033 "Uninstall LiteSave"
LangString InkWelcome 2052 "欢迎安装轻存"
LangString InkWelcome 1033 "Welcome to LiteSave"
LangString InkPath 2052 "仅为当前 Windows 用户安装。"
LangString InkPath 1033 "Install for the current Windows user."
LangString InkFolder 2052 "安装位置"
LangString InkFolder 1033 "Installation folder"
LangString InkDone 2052 "安装完成"
LangString InkDone 1033 "LiteSave is ready"
LangString InkDoneText 2052 "首次使用部分功能时，轻存会自动下载所需组件。"
LangString InkDoneText 1033 "Some features download extra components on first use."
LangString InkRun 2052 "启动轻存"
LangString InkRun 1033 "Launch LiteSave"

!macro NSIS_HOOK_PREFINISHPAGE
  LangString InkVersion 2052 "LiteSave  ${VERSION}    ·    Windows x64"
  LangString InkVersion 1033 "LiteSave  ${VERSION}    ·    Windows x64"
  !undef MUI_FINISHPAGE_NOAUTOCLOSE
  !define MUI_FINISHPAGE_RUN_TEXT "$(InkRun)"
!macroend

!macro InkInit PREFIX
Function ${PREFIX}InkGui
  IfSilent done
  Push $0
  StrCpy $0 $LANGUAGE
  reelink_setup::Style /NOUNLOAD
  Pop $0
  done:
FunctionEnd
!macroend
!insertmacro InkInit ""
!insertmacro InkInit "un."
