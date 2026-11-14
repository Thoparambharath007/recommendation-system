@echo off
cd /d "%~dp0"
echo Running SmartShirts tests... (results also saved to test_results.txt)
set PYTHONPATH=%~dp0.vendor
if exist ".venv\Scripts\python.exe" (set PY=.venv\Scripts\python.exe) else (set PY=python)
%PY% -m unittest discover -s tests -v > test_results.txt 2>&1
type test_results.txt
echo.
echo Done. You can close this window.
pause
