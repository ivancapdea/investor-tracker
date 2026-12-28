"""Notificaciones de Windows, sin dependencias: las muestra el PowerShell del sistema."""

import os
import subprocess
import sys
from xml.sax.saxutils import escape

from registro import log

APP_URL = "http://localhost:8000/"
# Windows solo muestra avisos de aplicaciones registradas; PowerShell siempre lo está
_APP_ID = r"{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe"
# El contenido llega por variables de entorno: el nombre de un activo nunca forma parte del comando
_SCRIPT = """
$ErrorActionPreference = 'Stop'
[void][Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]
[void][Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom, ContentType = WindowsRuntime]
$xml = New-Object Windows.Data.Xml.Dom.XmlDocument
$xml.LoadXml($env:INVESTOR_TOAST_XML)
$notifier = [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($env:INVESTOR_TOAST_APP)
$notifier.Show((New-Object Windows.UI.Notifications.ToastNotification $xml))
if ("$($notifier.Setting)" -ne 'Enabled') { exit 2 }
"""


def notify_windows(title: str, body: str) -> bool:
    """Muestra una notificación que abre la app al pulsarla. False si Windows no puede mostrarla."""
    if sys.platform != "win32":
        return False
    toast = (
        f'<toast activationType="protocol" launch="{APP_URL}"><visual><binding template="ToastGeneric">'
        f"<text>{escape(title)}</text><text>{escape(body)}</text>"
        "</binding></visual></toast>"
    )
    powershell = os.path.join(
        os.environ.get("SystemRoot", r"C:\Windows"), "System32", "WindowsPowerShell", "v1.0", "powershell.exe"
    )
    try:
        result = subprocess.run(
            [powershell, "-NoProfile", "-NonInteractive", "-Command", _SCRIPT],
            env={**os.environ, "INVESTOR_TOAST_XML": toast, "INVESTOR_TOAST_APP": _APP_ID},
            creationflags=subprocess.CREATE_NO_WINDOW,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=20,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        # El mensaje del error llevaría la orden completa: basta con su tipo
        log.warning("[Alertas] No se pudo mostrar la notificación: %s", type(exc).__name__)
        return False
    if result.returncode:
        log.warning("[Alertas] Windows no mostró la notificación (código %s).", result.returncode)
    return result.returncode == 0
