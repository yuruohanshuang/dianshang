@echo off
setlocal
cd /d "%~dp0"
echo Creating desktop shortcut...

powershell -NoProfile -Command ^
  "$ws = New-Object -ComObject WScript.Shell;" ^
  "$sc = $ws.CreateShortcut([Environment]::GetFolderPath('Desktop') + '\客服 Agent 控制台.lnk');" ^
  "$sc.TargetPath = '%~dp0run_client.bat';" ^
  "$sc.WorkingDirectory = '%~dp0';" ^
  "$sc.IconLocation = 'C:\Windows\System32\shell32.dll,14';" ^
  "$sc.Description = '电商客服自动应答 Agent';" ^
  "$sc.Save();" ^
  "Write-Host 'Done: 桌面已创建快捷方式'"

echo.
pause
