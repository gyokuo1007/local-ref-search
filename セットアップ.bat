@echo off
rem Image search app: the first time, this sets up what is missing (Python, the libraries and the search model, about 3 GB,
rem all INSIDE this folder), then it makes the shortcut in this folder. It does NOT start the app: start it with the shortcut.
rem Keep this file ASCII: Windows reads .bat files in the system code page.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "tools\setup.ps1"
if errorlevel 1 (
  echo.
  pause
)