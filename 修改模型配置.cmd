@echo off
setlocal
cd /d "%~dp0"
"%~dp0runtime\python\python.exe" "%~dp0launcher\windows_launcher.py" configure
if errorlevel 1 pause
