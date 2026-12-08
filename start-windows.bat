@echo off
setlocal
title YTSS Full-Cast Table-Read Studio (spinwheel-pc)

cd /d "%~dp0"

echo ====================================================================
echo   YTSS Full-Cast Table-Read Studio — spinwheel-pc Launcher
echo ====================================================================

if not exist ".env" (
    echo [1/4] Creating initial .env from .env.example ...
    copy ".env.example" ".env" >nul
    echo       Default VAULT_PATH = C:\neuroprint\obsidian-tyss
    echo       Default MEDIA_PATH = C:\neuroprint\tyss-media
)

if not exist "C:\neuroprint\tyss-media" (
    mkdir "C:\neuroprint\tyss-media" 2>nul
)

where ffmpeg >nul 2>nul
if %errorlevel% neq 0 (
    echo [NOTE] ffmpeg not detected on PATH. Install via: winget install Gyan.FFmpeg
)

echo [2/4] Preparing Python 3.12 backend environment ...
if not exist "backend\.venv\Scripts\python.exe" (
    python -m venv "backend\.venv"
    "backend\.venv\Scripts\python.exe" -m pip install --upgrade pip
    "backend\.venv\Scripts\pip.exe" install -r "backend\requirements.txt"
)

echo [3/4] Preparing React + Vite Studio UI ...
if not exist "frontend\node_modules" (
    pushd frontend
    call npm install
    popd
)

echo [4/4] Starting FastAPI Backend (port 8420) and Studio UI (port 5173) ...
start "YTSS-Backend" cmd /k "cd /d %~dp0backend && .venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8420 --reload"
timeout /t 2 /nobreak >nul
start "YTSS-Frontend" cmd /k "cd /d %~dp0frontend && npm run dev -- --port 5173"
timeout /t 2 /nobreak >nul
start "" "http://localhost:5173"

echo.
echo Studio running at http://localhost:5173
endlocal
