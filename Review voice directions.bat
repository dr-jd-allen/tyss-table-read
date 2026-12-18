@echo off
setlocal
set "PYTHON=python"
if exist "%~dp0.venv\Scripts\python.exe" set "PYTHON=%~dp0.venv\Scripts\python.exe"
if exist "%~dp0backend\.venv\Scripts\python.exe" set "PYTHON=%~dp0backend\.venv\Scripts\python.exe"
if exist "%~dp0backend\.venv-gpu\Scripts\python.exe" set "PYTHON=%~dp0backend\.venv-gpu\Scripts\python.exe"
if "%~1"=="" (
  echo Drag an adapted Markdown script or its folder onto this file.
  pause
  exit /b 1
)
"%PYTHON%" "%~dp0backend\voice_map.py" --open %*
if errorlevel 1 pause
