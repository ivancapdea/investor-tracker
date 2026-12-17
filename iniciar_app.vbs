Set fso = CreateObject("Scripting.FileSystemObject")
Set WshShell = CreateObject("WScript.Shell")

appDir = fso.GetParentFolderName(WScript.ScriptFullName)
cmd = "cmd /c cd /d """ & appDir & """ && uvicorn main:app --host 0.0.0.0 --port 8000"

' Ejecutar FastAPI en segundo plano sin ventana de consola (0 = oculto, False = asíncrono)
WshShell.Run cmd, 0, False

' Esperar 2 segundos y abrir la aplicación en el navegador predeterminado
WScript.Sleep 2000
WshShell.Run "http://localhost:8000", 1, False
