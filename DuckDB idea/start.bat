@echo off
setlocal
cd /d "%~dp0"
title Shirt Studio Server
set "SHIRT_APP_PORT=8010"
powershell -NoProfile -Command "try { $r = Invoke-WebRequest -UseBasicParsing 'http://127.0.0.1:8010/' -TimeoutSec 3; if ($r.StatusCode -eq 200) { exit 0 } } catch {}; exit 1"
if not errorlevel 1 (
    echo Shirt Studio is already running.
    start "" "http://127.0.0.1:8010/"
    exit /b 0
)
echo Starting Shirt Studio at http://127.0.0.1:8010/
echo Keep this window open while using the app.
start "" "http://127.0.0.1:8010/"
if not exist ".venv\Scripts\python.exe" (
    echo First run: creating a Python environment and installing packages. This takes a few minutes...
    python -m venv .venv
    if errorlevel 1 (
        echo Python 3.11 or newer is required. Install it from python.org and tick "Add to PATH".
        pause
        exit /b 1
    )
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    ".venv\Scripts\python.exe" -m pip install -r requirements-query.txt
    if errorlevel 1 (
        echo Package installation failed. Check your internet connection and run start.bat again.
        rmdir /s /q .venv
        pause
        exit /b 1
    )
)
if not exist ".env" if exist ".env.example" (
    copy ".env.example" ".env" >nul
    echo Created .env from .env.example. Add your LLM API key there for LLM-first search.
)
".venv\Scripts\python.exe" launch.py
if errorlevel 1 (
    echo.
    echo Server could not start. See the error above.
    pause
)
endlocal
