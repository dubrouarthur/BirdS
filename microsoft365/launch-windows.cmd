@echo off
setlocal DisableDelayedExpansion
if not exist "%~dp0Bird-Windows.ps1" (
  echo Extrayez tout le ZIP, puis ouvrez Bird-Windows.cmd dans le dossier extrait.
  echo Extract the entire ZIP, then open Bird-Windows.cmd in the extracted folder.
  pause
  exit /b 1
)
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -File "%~dp0Bird-Windows.ps1"
if errorlevel 1 (
  echo Installation interrompue. Si les scripts sont bloques, contactez votre administrateur.
  echo Installation interrupted. If scripts are restricted, contact your administrator.
  echo https://www.askbird.io/?office=install
  pause
  exit /b 1
)
exit /b 0
