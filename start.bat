@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"
title Agent Launcher

echo ============================================================
echo   Customer Service Agent - Launcher
echo ============================================================
echo.

REM ---------- find python ----------
set "PY="
for %%P in ("C:\Python314\python.exe" "C:\Python313\python.exe" "C:\Python312\python.exe" "C:\Python311\python.exe" "C:\Python310\python.exe") do (
  if exist %%P if not defined PY set "PY=%%~P"
)
if not defined PY (
  for /f "delims=" %%P in ('where python 2^>nul') do (
    if not defined PY set "PY=%%P"
  )
)
if not defined PY (
  echo [FAIL] Python not found. Install Python 3.10+ first.
  pause & exit /b 1
)
"%PY%" -c "import sys; sys.exit(0 if sys.version_info>=(3,10) else 1)" 2>nul
if errorlevel 1 (
  echo [FAIL] Python too old. Need 3.10+.
  pause & exit /b 1
)
set "PYTHONIOENCODING=utf-8"
set "PYTHONPATH=."

REM ---------- browser port ----------
echo [1/2] Checking browser...
curl.exe -s --max-time 2 http://127.0.0.1:9222/json/version >nul 2>&1
if errorlevel 1 (
  echo.
  echo   Browser debug port NOT ready.
  choice /C YN /M "  Launch Chrome now"
  if !errorlevel!==1 (
    start "" "%~dp0probe\launch_existing.bat"
    echo   Chrome starting. Log in and open the Web Kefu page,
    echo   then run start.bat again.
    timeout /t 3 >nul
  )
  exit /b 2
)
echo   OK

REM ---------- launch (always SEND) ----------
echo.
echo [2/2] Starting services in SEND mode (customers will get replies)...
"%PY%" tools\launch.py --send
if errorlevel 1 (
  echo.
  echo [FAIL] Failed to start. Check logs\ folder.
  pause & exit /b 3
)

echo.
echo ============================================================
echo   READY - SEND MODE
echo.
echo   Dashboard : http://127.0.0.1:8080
echo   Logs      : logs\poller.log  logs\dashboard.log
echo   Stop      : double click stop.bat
echo ============================================================
echo.
start "" http://127.0.0.1:8080
timeout /t 3 >nul
exit
