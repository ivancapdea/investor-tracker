"""Fuentes que dan los precios de todas las skins en una sola descarga."""
import threading
from datetime import datetime
from typing import Any, Optional

from proveedores.cliente import FRESH_FOR, Provider, Reply
from registro import log


class Catalog(Provider):
    def __init__(self, *args, **options):
        super().__init__(*args, **options)
        self._lock = threading.Lock()
        self.items: dict[str, Any] = {}
        self.at = datetime.min

    def refresh(self) -> None:
        """Descarga el catálogo si ha caducado. Si falla, se queda el anterior."""
        with self._lock:
            if self.items and datetime.utcnow() - self.at < FRESH_FOR:
                return
            reply = self._download()
            try:
                items = self._read(reply.data)
            except Exception:  # no debe dejar sin precio en los demás mercados
                log.exception("[%s] Catálogo con un formato inesperado", self.name)
                return
            if items is None:
                self._warn(reply)
                return
            self.items, self.at = items, datetime.utcnow()
            log.info("[%s] Catálogo de precios actualizado (%s artículos).", self.name, len(items))

    def _download(self) -> Reply:
        raise NotImplementedError

    def _read(self, data: Any) -> Optional[dict[str, Any]]:
        """Lo que interesa de la respuesta, por nombre de skin. None si no es un catálogo."""
        raise NotImplementedError
