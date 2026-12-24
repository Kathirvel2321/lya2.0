@echo off
cd /d "%~dp0"
if exist ".venv-asr\Scripts\python.exe" (
    ".venv-asr\Scripts\python.exe" cloud\live_voice.py %*
) else (
    py -3 cloud\live_voice.py %*
)
if errorlevel 1 pause
