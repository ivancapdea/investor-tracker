@echo off
setlocal
title Investor APP Launcher (Modo Desarrollo)
echo =========================================
echo   Iniciando Investment Tracker (DEV)
echo =========================================
echo.

set "APP_DIR=%~dp0"
cd /d "%APP_DIR%"
set "PYTHONUTF8=1"

:: Usar el entorno virtual si tiene las dependencias; si no, el Python del sistema
set "PY=python"
"%APP_DIR%venv\Scripts\python.exe" -c "import fastapi, uvicorn, sqlalchemy, alembic, dotenv" >nul 2>&1 && set "PY=%APP_DIR%venv\Scripts\python.exe"

:: Solo en este equipo. Otros dispositivos: tailscale serve --bg 8000 y APP_ACCESS_TOKEN en .env
echo [1/3] Iniciando servidor Backend (puerto 8000)...
start "Backend - FastAPI" /d "%APP_DIR%." cmd /k ""%PY%" -m uvicorn main:app --app-dir "%APP_DIR%." --host 127.0.0.1 --port 8000 --reload"

echo [2/3] Iniciando servidor Frontend (puerto 5173)...
start "Frontend - React" /d "%APP_DIR%frontend" cmd /k "npm run dev"

echo [3/3] Esperando a que el servidor responda...
powershell -NoProfile -Command "for ($i = 0; $i -lt 30; $i++) { try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 http://localhost:8000/api/health | Out-Null; exit 0 } catch { Start-Sleep 1 } }; exit 1"
if errorlevel 1 echo AVISO: el backend no responde. Revisa la ventana "Backend - FastAPI".
start http://localhost:5173/

echo.
echo =========================================
echo   Aplicacion iniciada en modo desarrollo.
echo   Puedes minimizar esta ventana.
echo =========================================
