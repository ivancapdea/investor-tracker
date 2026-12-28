"""Waxpeer: anuncio más barato de cada skin."""
from typing import Any, Optional

from proveedores.catalogo import Catalog
from proveedores.cliente import Price, Reply

PRICES_URL = "https://api.waxpeer.com/v1/prices?game=csgo"


class Waxpeer(Catalog):
    id, name = "waxpeer", "Waxpeer"

    def _download(self) -> Reply:
        return self._get(PRICES_URL, timeout=12)

    def _read(self, data: Any) -> Optional[dict[str, float]]:
        """Los precios vienen en milésimas de dólar."""
        if not isinstance(data, dict):
            return None
        return {i["name"]: i["min"] / 1000 for i in data.get("items", []) if i.get("name") and i.get("min") and i["min"] > 0}

    def price(self, name: str) -> Optional[Price]:
        """Según el último catálogo descargado."""
        amount = self.items.get(name)
        return Price(amount, "USD", self.id, self.at) if amount else None
