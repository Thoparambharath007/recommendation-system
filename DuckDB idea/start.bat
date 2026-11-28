@echo off
setlocal
rem SmartShirts: double-click this file to start the app, then use the browser tab it opens.
cd /d "%~dp0"
title Shirt Studio Server
set "SHIRT_APP_PORT=8010"
set "APP_URL=http://127.0.0.1:%SHIRT_APP_PORT%/"
set "PY=.venv\Scripts\python.exe"

rem 1) Is the app already running?
powershell -NoProfile -Command "try { $r = Invoke-WebRequest -UseBasicParsing '%APP_URL%' -TimeoutSec 3; if ($r.StatusCode -eq 200) { exit 0 } } catch {}; exit 1"
if errorlevel 1 goto check_python
echo SmartShirts is already running at %APP_URL%
echo If you changed the code, close the other "Shirt Studio Server" window and run start.bat again.
start "" "%APP_URL%"
timeout /t 8 >nul
exit /b 0

:check_python
rem 2) Make sure the private Python environment exists and has every package.
if not exist "%PY%" goto create_env
"%PY%" -c "import duckdb, sqlglot, fastapi, uvicorn, pandas, pyarrow, requests, dotenv" >nul 2>&1
if not errorlevel 1 goto check_env_file
echo Some packages are missing. Repairing the Python environment...
goto install_packages

:create_env
echo First run: creating a Python environment and installing packages. This takes a few minutes...
set "BASE_PY=python"
where python >nul 2>&1
if errorlevel 1 set "BASE_PY=py -3"
%BASE_PY% -m venv .venv
if errorlevel 1 goto no_python

:install_packages
"%PY%" -m pip install --upgrade pip
"%PY%" -m pip install -r requirements-query.txt
if errorlevel 1 goto install_failed

:check_env_file
rem 3) Settings: the LLM key lives in .env (search still works without it, using the built-in rules).
if not exist ".env" if exist ".env.example" (
    copy ".env.example" ".env" >nul
    echo Created .env from .env.example. Add your LLM API key there for LLM-first search.
)

rem 4) Open the browser only once the server answers, then run the server in this window.
start "" /b powershell -NoProfile -WindowStyle Hidden -Command "for ($i = 0; $i -lt 120; $i++) { try { Invoke-WebRequest -UseBasicParsing '%APP_URL%' -TimeoutSec 2 | Out-Null; Start-Process '%APP_URL%'; exit } catch { Start-Sleep -Seconds 1 } }"
echo Starting SmartShirts at %APP_URL%
echo The browser opens by itself when the app is ready. Keep this window open while you use the app.
echo To stop the app, close this window or press Ctrl+C.
"%PY%" launch.py
if errorlevel 1 (
    echo.
    echo The server stopped with an error. See the message above.
    pause
)
endlocal
exit /b 0

:no_python
echo Python 3.11 or newer is required. Install it from python.org and tick "Add python.exe to PATH", then run start.bat again.
pause
exit /b 1

:install_failed
echo Package installation failed. Check your internet connection and run start.bat again.
pause
exit /b 1
