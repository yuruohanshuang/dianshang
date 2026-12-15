@echo off
setlocal
cd /d "%~dp0"
set "PY="
for %%P in ("C:\Python314\python.exe" "C:\Python313\python.exe" "C:\Python312\python.exe" "C:\Python311\python.exe") do (
  if exist %%P if not defined PY set "PY=%%~P"
)
if not defined PY (
  for /f "delims=" %%P in ('where python 2^>nul') do if not defined PY set "PY=%%P"
)
echo Stopping Agent services...
"%PY%" tools\launch.py --stop
echo Done.
timeout /t 2 >nul
exit
