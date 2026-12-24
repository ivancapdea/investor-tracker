# Publica Investment Tracker en tu red privada de Tailscale (solo tus dispositivos, con HTTPS).
#   configurar_tailscale.ps1              activa  https://<este-pc>.<tu-tailnet>.ts.net
#   configurar_tailscale.ps1 -Desactivar  deja de publicarla
# Requisitos: Tailscale instalado y con sesion iniciada, la app en marcha (iniciar_app.vbs)
# y APP_ACCESS_TOKEN definido en .env.
param([switch]$Desactivar)

$ErrorActionPreference = 'Stop'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$appDir = $PSScriptRoot

function Stop-WithError([string]$message) {
    Write-Host ''
    Write-Host "ERROR: $message" -ForegroundColor Red
    exit 1
}

function Get-StatusCode([string]$url, [hashtable]$headers = @{}) {
    try {
        return (Invoke-WebRequest -UseBasicParsing -TimeoutSec 10 -Headers $headers $url).StatusCode
    } catch [System.Net.WebException] {
        if ($_.Exception.Response) { return [int]$_.Exception.Response.StatusCode }
        return 0
    }
}

# --- Tailscale instalado y conectado ---------------------------------------
$tailscale = Get-Command tailscale -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source
if (-not $tailscale) {
    $candidate = Join-Path $env:ProgramFiles 'Tailscale\tailscale.exe'
    if (Test-Path $candidate) { $tailscale = $candidate }
}
if (-not $tailscale) {
    Stop-WithError ("Tailscale no esta instalado. Descargalo de https://tailscale.com/download " +
        "o ejecuta: winget install --id Tailscale.Tailscale ; despues inicia sesion y vuelve a ejecutar este script.")
}

$status = & $tailscale status --json | Out-String | ConvertFrom-Json
if ($status.BackendState -ne 'Running') {
    Stop-WithError "Tailscale no esta conectado (estado: $($status.BackendState)). Abre Tailscale e inicia sesion."
}
$dnsName = "$($status.Self.DNSName)".TrimEnd('.')
if (-not $dnsName) { Stop-WithError 'Este equipo no tiene nombre en la tailnet. Activa MagicDNS en la consola de Tailscale.' }
$publicUrl = "https://$dnsName"

if ($Desactivar) {
    & $tailscale serve --https=443 off
    if ($LASTEXITCODE -ne 0) { Stop-WithError 'Tailscale no pudo desactivar la publicacion.' }
    Write-Host "Publicacion desactivada: $publicUrl ya no da acceso a la aplicacion."
    exit 0
}

# --- La app debe ser la version nueva y escuchar solo en este equipo ------
if ((Get-StatusCode 'http://127.0.0.1:8000/api/health') -ne 200) {
    Stop-WithError 'La aplicacion no esta en marcha. Iniciala con iniciar_app.vbs y repite.'
}
$listening = @(Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue |
    Where-Object { $_.LocalAddress -notin @('127.0.0.1', '::1') })
if ($listening) {
    Stop-WithError ('El servidor en marcha acepta conexiones de toda la red: se inicio con la configuracion anterior. ' +
        'Ejecuta detener_app.bat, despues iniciar_app.vbs, y repite.')
}

# --- Clave de acceso definida (no se muestra) ------------------------------
$envFile = Join-Path $appDir '.env'
$tokenLine = if (Test-Path $envFile) {
    Get-Content $envFile | Where-Object { $_ -match '^\s*APP_ACCESS_TOKEN\s*=\s*\S' }
}
if (-not $tokenLine) {
    Stop-WithError ('Falta APP_ACCESS_TOKEN en .env. Genera una clave con: ' +
        'python -c "import secrets; print(secrets.token_urlsafe(32))" , anadela como ' +
        'APP_ACCESS_TOKEN=<clave>, reinicia la app (detener_app.bat e iniciar_app.vbs) y repite.')
}

# El servidor lee .env solo al arrancar. Con cabecera de proxy responde como a un dispositivo remoto:
# 401 = pide la clave (correcto); 403 = arranco sin ella.
$remoteCode = Get-StatusCode 'http://127.0.0.1:8000/api/inversiones' @{ 'X-Forwarded-For' = '100.64.0.1' }
if ($remoteCode -eq 403) {
    Stop-WithError ('El servidor arranco antes de que anadieras la clave a .env. ' +
        'Ejecuta detener_app.bat, despues iniciar_app.vbs, y repite.')
} elseif ($remoteCode -ne 401) {
    Stop-WithError "El servidor no pide la clave como se esperaba (respuesta: $remoteCode). No se ha publicado nada."
}

# --- Publicar ------------------------------------------------------------------
Write-Host "Publicando la aplicacion en $publicUrl ..."
Write-Host '(La primera vez Tailscale puede pedir que actives los certificados HTTPS de tu tailnet en el navegador.)'
& $tailscale serve --bg 8000
if ($LASTEXITCODE -ne 0) { Stop-WithError 'Tailscale no pudo publicar la aplicacion. Revisa el mensaje anterior.' }

# --- Comprobar que sin clave no se ven los datos -------------------------------
$code = Get-StatusCode "$publicUrl/api/inversiones"
if ($code -eq 200) {
    & $tailscale serve --https=443 off | Out-Null
    Stop-WithError 'La aplicacion respondia sin pedir la clave. Se ha desactivado la publicacion por seguridad.'
}

Write-Host ''
Write-Host "Listo. Abre $publicUrl en tus dispositivos con Tailscale." -ForegroundColor Green
Write-Host 'La primera vez la aplicacion pedira la clave de acceso (APP_ACCESS_TOKEN de .env).'
if ($code -eq 401) {
    Write-Host 'Comprobado: sin clave, el servidor no entrega datos.'
} else {
    Write-Host "No se pudo comprobar desde este PC (respuesta: $code). Desde el movil debe pedir la clave."
}
Write-Host 'Para dejar de publicarla: configurar_tailscale.bat desactivar'
exit 0
