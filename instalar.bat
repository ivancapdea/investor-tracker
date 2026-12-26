@echo off
setlocal
title Instalar Investment Tracker
cd /d "%~dp0"

:: Prepara la app en un equipo nuevo o tras descargar cambios. No toca los datos.
where python >nul 2>&1 || (echo ERROR: falta Python 3.14: https://www.python.org/downloads/ & goto fail)
where npm >nul 2>&1 || (echo ERROR: falta Node.js 24: https://nodejs.org/ & goto fail)

echo [1/3] Instalando las dependencias de Python en la carpeta venv...
if not exist venv\Scripts\python.exe python -m venv venv || goto fail
venv\Scripts\python.exe -m pip install -r requirements.txt || goto fail

echo [2/3] Instalando las dependencias de la interfaz...
cd frontend
call npm ci || goto fail

echo [3/3] Compilando la interfaz...
call npm run build || goto fail
cd ..

if not exist .env copy .env.example .env >nul
echo.
echo Listo. Abre la aplicacion con iniciar_app.vbs
pause
exit /b 0

:fail
echo.
echo La instalacion no se ha completado. Revisa el mensaje anterior.
pause
exit /b 1
