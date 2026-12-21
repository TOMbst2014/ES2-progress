@echo off
cd /d "%~dp0"
set PYTHONUTF8=1
python tools\progress_sync.py watch --review
pause
