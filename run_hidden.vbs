Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
projDir = fso.GetParentFolderName(WScript.ScriptFullName)
shell.CurrentDirectory = projDir
pythonw = fso.BuildPath(projDir, ".venv\Scripts\pythonw.exe")
shell.Run """" & pythonw & """ -m elysia.main", 0, False
