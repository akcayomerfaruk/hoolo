!macro customUnInstall
  # A new version first runs the uninstaller of the old one; alarms and starting with Windows must survive that.
  ${ifNot} ${isUpdated}
    SetOutPath "$PLUGINSDIR"
    File /oname=hoolo-uninstall-cleanup.ps1 "${PROJECT_DIR}\..\scripts\uninstall_cleanup.ps1"
    nsExec::ExecToLog '"$SYSDIR\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "$PLUGINSDIR\hoolo-uninstall-cleanup.ps1"'
  ${endIf}
!macroend
