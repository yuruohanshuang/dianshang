Option Explicit
' 客服 Agent 控制台 - 无窗口启动器

Dim fso, shell, root, pyw, candidates, i, target, cmd, logFile, ts

Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")

root = fso.GetParentFolderName(WScript.ScriptFullName)
shell.CurrentDirectory = root

' 写日志，方便排查
logFile = root & "\logs\launcher.log"
If Not fso.FolderExists(root & "\logs") Then fso.CreateFolder(root & "\logs")

Sub LogMsg(msg)
  Dim f
  On Error Resume Next
  Set f = fso.OpenTextFile(logFile, 8, True)
  f.WriteLine Now & "  " & msg
  f.Close
  On Error GoTo 0
End Sub

LogMsg "=== launcher start ==="

' 找装了 pywebview 的 Python（优先 Anaconda）
candidates = Array( _
  "D:\Anaconda\pythonw.exe", _
  "C:\Python314\pythonw.exe", _
  "C:\Python313\pythonw.exe", _
  "C:\Python312\pythonw.exe", _
  "C:\Python311\pythonw.exe" _
)

target = ""
For i = 0 To UBound(candidates)
  If fso.FileExists(candidates(i)) Then
    target = candidates(i)
    LogMsg "found pythonw: " & target
    Exit For
  End If
Next

If target = "" Then
  LogMsg "ERROR: no pythonw found"
  MsgBox "未找到 Python。请先安装 Python 3.10+ 和 pywebview。" & vbCrLf & vbCrLf & _
         "安装命令：" & vbCrLf & "    pip install pywebview", _
         vbCritical, "客服 Agent 启动失败"
  WScript.Quit 1
End If

' 检查 app.py 是否存在
If Not fso.FileExists(root & "\app.py") Then
  LogMsg "ERROR: app.py not found in " & root
  MsgBox "找不到 app.py。" & vbCrLf & "请确认启动器放在项目根目录。", _
         vbCritical, "客服 Agent 启动失败"
  WScript.Quit 1
End If

cmd = """" & target & """ """ & root & "\app.py"""
LogMsg "run: " & cmd

' 0 = 隐藏窗口, False = 不等待
shell.Run cmd, 0, False
LogMsg "launched"
