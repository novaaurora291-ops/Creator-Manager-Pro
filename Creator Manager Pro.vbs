' Creator Manager Pro launcher (v1.43.1): starts the app with pythonw, so no console window blinks before the splash.
' The Desktop shortcut "Creator Manager Pro" points here. RUN_APP.bat is still used for the first run / repairs
' (it creates .venv and installs requirements, which needs a console).
Option Explicit
Dim shell, fso, root, pythonw
Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
root = fso.GetParentFolderName(WScript.ScriptFullName)
pythonw = root & "\.venv\Scripts\pythonw.exe"
shell.CurrentDirectory = root
If fso.FileExists(pythonw) And fso.FileExists(root & "\.venv\Lib\site-packages\PySide6\__init__.py") Then
    shell.Run """" & pythonw & """ """ & root & "\main.py""", 1, False
Else
    shell.Run """" & root & "\RUN_APP.bat""", 1, False
End If
