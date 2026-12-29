@echo off
setlocal
set HF_HUB_OFFLINE=1
set TRANSFORMERS_OFFLINE=1
set HF_HUB_DISABLE_TELEMETRY=1
set PYTHONUTF8=1
start "" "%~dp0runtime\pythonw.exe" -X utf8 "%~dp0windows_launch.py"
