"""Mercado de la comunidad de Steam: anuncio más barato de una skin, en euros."""
import urllib.parse
from datetime import datetime
from typing import Optional

from proveedores.cliente import Memory, Price, Provider
from proveedores.mercados import parse_price
from registro import log

PRICE_URL = "https://steamcommunity.com/market/priceoverview/"
EURO = 3


class Steam(Provider):
    id, name = "steam", "Steam Market"

    def __init__(self, *args, **options):
        super().__init__(*args, **options)
        self.memory: Memory[Price] = Memory()
        self.limited_at = datetime.min  # cuándo pidió que no se le consultara más

    def price(self, name: str, since: datetime = datetime.max) -> Optional[Price]:
        """
        Si no responde, el último que dio. None si no lo hay.
        since: comienzo del refresco; si durante él ha pedido que no se le consulte más, devuelve None sin consultarle.
        """
        if self.limited_at >= since:
            return None
        known = self.memory.fresh(name)
        if known:
            return known.value
        # Sin cabecera Accept: junto a un User-Agent propio, Steam responde siempre 429 (comprobado el 28-12-2026)
        reply = self._get(f"{PRICE_URL}?currency={EURO}&appid=730&market_hash_name={urllib.parse.quote(name)}", name, pause=1.5)
        if isinstance(reply.data, dict):
            text = reply.data.get("lowest_price") or reply.data.get("median_price")
            amount = parse_price(text) if reply.data.get("success") else None
            now = datetime.utcnow()
            return self.memory.save(name, None if amount is None else Price(amount, "EUR", self.id, now), now)
        if reply.status == 429:
            log.warning("[Steam Market] HTTP 429 para '%s': no se consulta más en este ciclo.", name)
            self.limited_at = datetime.utcnow()
        else:
            self._warn(reply, name)
        return self.memory.last(name)

    def last_price(self, name: str) -> Optional[Price]:
        """Lo último que dio, sin consultar nada."""
        return self.memory.last(name)
