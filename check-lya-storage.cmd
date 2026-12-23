@echo off
cd /d "%~dp0"
if exist ".venv-ui\Scripts\python.exe" (
    ".venv-ui\Scripts\python.exe" -B tools\check_storage.py %*
) else (
    py -3 -B tools\check_storage.py %*
)
pause
