@echo off
rem Set up this app after getting it from GitHub: Python, the libraries and the search model (about 3 GB to download).
rem Everything is put INSIDE this folder; nothing is installed in Windows. Safe to run again.
rem Keep this file ASCII: Windows reads .bat files in the system code page.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "tools\setup.ps1"
echo.
pause
