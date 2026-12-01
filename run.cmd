@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0"
set PYTHONUTF8=1
python -u main.py --open
if errorlevel 1 pause
