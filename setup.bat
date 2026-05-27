@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

set PYTHON_CMD=python
python --version >nul 2>nul
if errorlevel 1 (
  py -3.12 --version >nul 2>nul
  if errorlevel 1 (
    echo Python 3.12 is required
    exit /b 1
  )
  set PYTHON_CMD=py -3.12
)

%PYTHON_CMD% -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
python bootstrap.py --skip-install %*
endlocal
