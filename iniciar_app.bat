@echo off
title Investor APP Launcher
echo =========================================
echo   Iniciando Investment Tracker v1.0
echo =========================================
echo.

:: 1. Arrancar el Backend con FastAPI en una nueva ventana
echo [1/3] Iniciando servidor Backend (FastAPI)...
start "Backend - FastAPI" cmd /k "cd /d "%~dp0" && uvicorn main:app --reload"

:: 2. Arrancar el Frontend con React/Vite en una nueva ventana
echo [2/3] Iniciando servidor Frontend (React + Vite)...
start "Frontend - React" cmd /k "cd /d "%~dp0frontend" && npm run dev"

:: 3. Esperar 3 segundos para asegurar que los servidores respondan y abrir el navegador
echo [3/3] Abriendo interfaz en el navegador...
timeout /t 3 /nobreak >nul
start http://localhost:5173/

echo.
echo =========================================
echo   Aplicacion iniciada correctamente.
echo   Puedes minimizar esta ventana.
echo =========================================