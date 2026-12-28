"""CSFloat: anuncio más barato de una skin y ventas de cada día. Los anuncios necesitan una clave."""
import urllib.parse
from datetime import datetime
from typing import Optional

from proveedores.cliente import DailyPrices, Memory, Price, Provider, Reply
from registro import log

LISTINGS_URL = "https://csfloat.com/api/v1/listings"
# La usa la propia web de CSFloat, pero no está documentada: puede cambiar sin aviso
SALES_URL = "https://csfloat.com/api/v1/history/{name}/graph"


class CSFloat(Provider):
    id, name = "csfloat", "CSFloat"

    def __init__(self, *args, api_key: str = "", **options):
        super().__init__(*args, **options)
        self.api_key = api_key
        self.memory: Memory[Price] = Memory()
        self.limited_at = datetime.min  # cuándo pidió que no se le consultara más

    def price(self, name: str, since: datetime = datetime.max) -> Optional[Price]:
        """
        Si no responde, el último que dio. None si no hay ninguno a la venta.
        since: comienzo del refresco; si durante él ha pedido que no se le consulte más, no se le consulta.
        """
        known = self.memory.fresh(name)
        if known:
            return known.value
        if self.limited_at >= since:
            return self.memory.last(name)

        # Sin estos filtros devuelve primero subastas, cuya puja no es un precio de venta
        url = f"{LISTINGS_URL}?market_hash_name={urllib.parse.quote(name)}&limit=1&sort_by=lowest_price&type=buy_now"
        reply = self._get(url, name, pause=0.3, headers={"Authorization": self.api_key} if self.api_key else None)
        self._check_limit(reply, name)
        if reply.data is None:
            return self.memory.last(name)
        listings = reply.data if isinstance(reply.data, list) else reply.data.get("data")
        cents = listings[0].get("price") if listings and isinstance(listings, list) else None
        now = datetime.utcnow()
        return self.memory.save(name, None if cents is None else Price(float(cents) / 100, "USD", self.id, now), now)

    def _check_limit(self, reply: Reply, name: str) -> None:
        if reply.status == 429:
            log.warning("[CSFloat] HTTP 429 para '%s': no se consulta más en este ciclo.", name)
            self.limited_at = datetime.utcnow()
            return
        self._warn(reply, name)
        remaining = str(reply.headers.get("X-RateLimit-Remaining", ""))
        if remaining.isdecimal() and int(remaining) <= 1:
            log.info("[CSFloat] Límite de peticiones casi agotado: no se consulta más en este ciclo.")
            self.limited_at = datetime.utcnow()

    def daily(self, name: str) -> DailyPrices:
        """Precio medio de las ventas de cada día; faltan los días sin ventas."""
        sales = self._get(SALES_URL.format(name=urllib.parse.quote(name, safe="")), name, section="Ventas").data
        return DailyPrices({
            sale["day"][:10]: float(sale["avg_price"]) / 100
            for sale in (sales if isinstance(sales, list) else [])
            if isinstance(sale, dict) and sale.get("day") and sale.get("avg_price")
        }, "USD")
