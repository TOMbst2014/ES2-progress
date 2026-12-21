@echo off
cd /d "%~dp0"
python tools\build_desktop.py
if errorlevel 1 pause
