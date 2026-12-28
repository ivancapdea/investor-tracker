' Inicia la aplicacion en segundo plano y abre el navegador cuando el servidor responde
Option Explicit
Dim fso, shell, appDir, python, startLog, i

Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
appDir = fso.GetParentFolderName(WScript.ScriptFullName)
' Mensajes de este arranque. La aplicacion escribe los suyos en servidor.log
startLog = appDir & "\arranque.log"
shell.CurrentDirectory = appDir
shell.Environment("PROCESS")("PYTHONUTF8") = "1"

If Not ServerReady() Then
    ' Usar el entorno virtual si tiene las dependencias; si no, el Python del sistema
    python = appDir & "\venv\Scripts\python.exe"
    If Not fso.FileExists(python) Then
        python = "python"
    ElseIf shell.Run("""" & python & """ -c ""import fastapi, uvicorn, sqlalchemy, alembic, dotenv""", 0, True) <> 0 Then
        python = "python"
    End If

    ' Solo escucha en este equipo; los demas dispositivos entran con tailscale serve
    ' 0 = ventana oculta, False = no esperar
    shell.Run "cmd /c """"" & python & """ -m uvicorn main:app --app-dir """ & appDir & _
        """ --host 127.0.0.1 --port 8000 --no-access-log > """ & startLog & """ 2>&1""", 0, False

    For i = 1 To 60
        If ServerReady() Then Exit For
        WScript.Sleep 500
    Next
End If

If ServerReady() Then
    shell.Run "http://localhost:8000", 1, False
Else
    MsgBox "El servidor no ha arrancado. Revisa el archivo:" & vbCrLf & startLog, vbExclamation, "Investment Tracker"
End If

Function ServerReady()
    Dim http
    ServerReady = False
    On Error Resume Next
    Set http = CreateObject("MSXML2.ServerXMLHTTP.6.0")
    http.setTimeouts 1000, 1000, 1000, 2000
    http.open "GET", "http://127.0.0.1:8000/api/health", False
    http.send
    If Err.Number = 0 Then ServerReady = (http.status = 200)
    On Error GoTo 0
End Function
