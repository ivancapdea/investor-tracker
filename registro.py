"""
Registro de la aplicación: servidor.log, junto a la base de datos, en UTF-8 y con un tamaño máximo.

Sirve para saber qué falló y cuándo. No se escriben importes, cantidades ni claves: de un error de red
solo se anota su tipo, porque el mensaje puede llevar la dirección completa con la clave.
"""
import logging
import platform
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG_NAME = "investor"
MAX_BYTES = 1_000_000
OLD_FILES_KEPT = 3

log = logging.getLogger(LOG_NAME)
# Uvicorn no pasa sus mensajes al registro general: aquí llegan los errores de las peticiones
_LOGGERS = (log, logging.getLogger("uvicorn"))
_handlers: list[logging.Handler] = []


def start_logging(path: Path) -> None:
    """Empieza a escribir en ese archivo. Si no se puede abrir, la aplicación funciona igual, sin registro."""
    stop_logging()
    log.setLevel(logging.INFO)
    if sys.stderr and sys.stderr.isatty():
        # Uvicorn ya escribe lo suyo en la consola
        console = logging.StreamHandler()
        console.setFormatter(logging.Formatter("%(message)s"))
        log.addHandler(console)
        _handlers.append(console)
    try:
        file = RotatingFileHandler(path, maxBytes=MAX_BYTES, backupCount=OLD_FILES_KEPT, encoding="utf-8")
    except OSError as e:
        log.warning("[Registro] No se puede escribir en %s: %s", path.name, type(e).__name__)
        return
    file.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S"))
    for logger in _LOGGERS:
        logger.addHandler(file)
    _handlers.append(file)

    environment = "entorno virtual" if sys.prefix != sys.base_prefix else "Python del sistema"
    log.info("[Arranque] Python %s (%s)", platform.python_version(), environment)


def stop_logging() -> None:
    """Cierra el archivo: Windows no deja borrarlo ni moverlo mientras está abierto."""
    while _handlers:
        handler = _handlers.pop()
        for logger in _LOGGERS:
            logger.removeHandler(handler)
        handler.close()
