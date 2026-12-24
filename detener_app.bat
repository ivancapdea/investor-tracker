@echo off
title Detener Investment Tracker
echo =========================================
echo   Deteniendo Investment Tracker...
echo =========================================
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0detener_app.ps1"
timeout /t 2 /nobreak >nul
