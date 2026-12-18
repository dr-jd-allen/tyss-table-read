@echo off
setlocal EnableDelayedExpansion
title YTSS Full-Cast Table-Read Studio v2 - RTX 5080

cd /d "%~dp0"

echo ====================================================================
echo   YTSS Full-Cast Table-Read Studio v2 -- spinwheel-pc RTX 5080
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

set "VENV_DIR=backend\.venv-gpu"
if not exist "!VENV_DIR!\Scripts\uvicorn.exe" (
    set "VENV_DIR=backend\.venv"
)

echo [2/4] Using Python backend environment: !VENV_DIR!
if not exist "!VENV_DIR!\Scripts\python.exe" (
    python -m venv "backend\.venv"
    "backend\.venv\Scripts\python.exe" -m pip install --upgrade pip
    "backend\.venv\Scripts\pip.exe" install -r "backend\requirements.txt"
    set "VENV_DIR=backend\.venv"
)

echo [3/4] Preparing React + Vite Studio UI ...
if not exist "frontend\node_modules" (
    pushd "frontend"
    call npm install
    popd
)

netstat -ano | findstr /R ":8420 .*LISTENING" >nul 2>nul
if !errorlevel! neq 0 (
    echo [4/4] Starting FastAPI Backend on http://127.0.0.1:8420 ...
    start "YTSS-Backend" cmd /k "cd /d ""%~dp0backend"" && ""%~dp0!VENV_DIR!\Scripts\uvicorn.exe"" app.main:app --host 127.0.0.1 --port 8420"
    timeout /t 2 /nobreak >nul
) else (
    echo [4/4] FastAPI Backend already listening on port 8420.
)

netstat -ano | findstr /R ":5173 .*LISTENING" >nul 2>nul
if !errorlevel! neq 0 (
    echo       Starting Studio UI on http://localhost:5173 ...
    start "YTSS-Frontend" cmd /k "cd /d ""%~dp0frontend"" && npm.cmd run dev -- --port 5173"
    timeout /t 2 /nobreak >nul
) else (
    echo       Studio UI already listening on port 5173.
)

start "" "http://localhost:5173"
echo.
echo Studio running at http://localhost:5173
endlocal
