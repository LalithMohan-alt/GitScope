@echo off
title GitScope
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo Creating virtual environment...
  call :create_venv
  if errorlevel 1 goto :failed
)

call ".venv\Scripts\activate.bat"
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
if errorlevel 1 goto :failed

python -m uvicorn backend.app.main:app --reload
pause
exit /b 0

:create_venv
where py >nul 2>nul
if errorlevel 1 (
  echo ERROR: Python launcher "py" was not found. Install Python 3.10+ and re-run.
  exit /b 1
)

py -3 -m venv .venv
if not errorlevel 1 exit /b 0

echo Default Python 3 is not configured; trying installed CPython runtimes...
for /f "tokens=1" %%A in ('py -0 ^| findstr /B " -"') do (
  rmdir /s /q .venv 2>nul
  py %%A -m venv .venv
  if not errorlevel 1 exit /b 0
)

echo ERROR: Could not create a virtual environment with any installed Python runtime.
exit /b 1

:failed
echo.
echo Setup failed. See the error above.
pause
exit /b 1
