@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" (
  python -m venv .venv
  if errorlevel 1 goto fail
)
"%PY%" -c "import fastapi, uvicorn, httpx, dotenv, python_multipart, openpyxl, playwright, docx, pypdf" 2>nul
if errorlevel 1 (
  "%PY%" -m pip install -r requirements.txt
  if errorlevel 1 goto fail
)
"%PY%" app.py %*
if errorlevel 1 goto fail
exit /b 0
:fail
echo Launch failed. Check the error above.
pause
exit /b 1
