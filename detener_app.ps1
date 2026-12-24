# Detiene solo el servidor de esta aplicacion, no otros Uvicorn del equipo.
param([switch]$Simular)

$appDir = $PSScriptRoot
$portOwners = @(Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue |
    Select-Object -ExpandProperty OwningProcess)

# Es de esta aplicacion si se lanzo con su carpeta o si atiende el puerto 8000
$servers = @(Get-CimInstance Win32_Process | Where-Object {
    $_.Name -match '^(python|pythonw|uvicorn)' -and
    $_.CommandLine -like '*uvicorn*main:app*' -and
    ($_.CommandLine.IndexOf($appDir, [StringComparison]::OrdinalIgnoreCase) -ge 0 -or
     $portOwners -contains $_.ProcessId)
})

if (-not $servers) {
    Write-Host 'No hay ningun servidor de Investment Tracker en marcha.'
    exit 0
}

foreach ($server in $servers) {
    if ($Simular) {
        Write-Host "Se detendria el proceso $($server.ProcessId): $($server.CommandLine)"
    } else {
        # /T incluye los procesos hijos que crea --reload
        taskkill /PID $server.ProcessId /T /F 2>&1 | Out-Null
    }
}
if (-not $Simular) { Write-Host 'Servidor detenido.' }
exit 0
