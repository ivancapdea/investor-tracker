@echo off
title Investment Tracker - Tailscale
:: configurar_tailscale.bat             publica la app en tu tailnet
:: configurar_tailscale.bat desactivar  deja de publicarla
if /i "%~1"=="desactivar" (
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0configurar_tailscale.ps1" -Desactivar
) else (
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0configurar_tailscale.ps1"
)
echo.
pause
