@echo off
title Detener Investment Tracker
echo =========================================
echo   Deteniendo Investment Tracker...
echo =========================================
echo.

:: Cerrar procesos de uvicorn.exe si existen
taskkill /F /IM uvicorn.exe >nul 2>&1

:: Cerrar procesos de Python que ejecuten uvicorn main:app
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { ($_.Name -match 'python|uvicorn') -and ($_.CommandLine -like '*uvicorn*main:app*') } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"

echo Servidor en segundo plano detenido correctamente.
timeout /t 2 /nobreak >nul
