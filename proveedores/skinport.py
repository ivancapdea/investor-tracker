"""Skinport: anuncio más barato de cada skin y una referencia de su precio en Steam."""
from typing import Any, Optional

from proveedores.catalogo import Catalog
from proveedores.cliente import Price, Reply, positive

ITEMS_URL = "https://api.skinport.com/v1/items"


class Skinport(Catalog):
    id, name = "skinport", "Skinport"

    def _download(self) -> Reply:
        return self._get(ITEMS_URL, params={"app_id": 730, "currency": "EUR"}, timeout=15)

    def _read(self, data: Any) -> Optional[dict[str, tuple[float, float]]]:
        if not isinstance(data, list):
            return None
        return {
            i["market_hash_name"]: (positive(i.get("min_price")), positive(i.get("suggested_price")))
            for i in data if i.get("market_hash_name")
        }

    def price(self, name: str) -> Optional[Price]:
        """Según el último catálogo descargado."""
        amount, _ = self.items.get(name, (0, 0))
        return Price(amount, "EUR", self.id, self.at) if amount else None

    def steam_reference(self, name: str) -> Optional[Price]:
        """Precio sugerido por Skinport, que sigue al de Steam: para cuando Steam no responde."""
        _, amount = self.items.get(name, (0, 0))
        return Price(amount, "EUR", self.id, self.at, estimated=True) if amount else None
