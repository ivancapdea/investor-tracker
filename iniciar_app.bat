@echo off
title Investor APP Launcher (Modo Desarrollo)
echo =========================================
echo   Iniciando Investment Tracker (DEV)
echo =========================================
echo.

:: 1. Arrancar el Backend con FastAPI accesible por LAN / Tailscale
echo [1/3] Iniciando servidor Backend (FastAPI 0.0.0.0:8000)...
start "Backend - FastAPI" cmd /k "cd /d "%~dp0" && uvicorn main:app --host 0.0.0.0 --port 8000 --reload"

:: 2. Arrancar el Frontend con React/Vite accesible por LAN / Tailscale
echo [2/3] Iniciando servidor Frontend (React + Vite 0.0.0.0:5173)...
start "Frontend - React" cmd /k "cd /d "%~dp0frontend" && npm run dev -- --host 0.0.0.0"

:: 3. Esperar 3 segundos para asegurar que los servidores respondan y abrir el navegador
echo [3/3] Abriendo interfaz en el navegador...
timeout /t 3 /nobreak >nul
start http://localhost:5173/

echo.
echo =========================================
echo   Aplicacion iniciada en modo desarrollo.
echo   Puedes minimizar esta ventana.
echo =========================================
