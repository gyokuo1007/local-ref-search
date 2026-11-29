@echo off
rem Make the shortcut of the image search app. It does NOT start the app: start it with the shortcut. (Keep this file ASCII: Windows reads .bat files in the system code page.)
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "tools\make_shortcut.ps1" >nul 2>&1
if errorlevel 1 (
  echo Could not make the shortcut. Please tell the person who gave you this app.
  pause
)
