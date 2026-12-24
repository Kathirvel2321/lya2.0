@echo off
cd /d "%~dp0"
if exist ".venv-ui\Scripts\python.exe" (
    ".venv-ui\Scripts\python.exe" -B tools\connect_storage.py %*
) else (
    py -3 -B tools\connect_storage.py %*
)
pause
