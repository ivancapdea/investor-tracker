"""steamwebapi.com: respaldo del precio de Steam, con el de otros mercados. Necesita una clave."""
import time
import urllib.parse
from datetime import datetime
from typing import Any

from proveedores.cliente import Memory, Price, Provider
from proveedores.mercados import canonical_market_name, is_excluded_market, parse_price
from registro import log

ITEM_URL = "https://www.steamwebapi.com/steam/api/item"
MARKETS = "buff163,skinport,dmarket,waxpeer,bitskins,skinbaron,csmoney"
STEAM_FIELDS = ("pricelatestsell", "pricelatest", "steam_price", "price", "pricelowest")
BLOCK_SECONDS = 86400  # tras agotar el límite diario


class SteamWebApi(Provider):
    id, name = "steamwebapi", "Steamwebapi"

    def __init__(self, *args, api_key: str = "", **options):
        super().__init__(*args, **options)
        self.api_key = api_key
        self.memory: Memory[dict[str, Price]] = Memory()
        self.blocked_until = 0.0

    def prices(self, name: str) -> dict[str, Price]:
        """Precio en cada mercado: {"steam" o nombre del mercado: precio}. Si no responde, lo último que dio."""
        if not self.api_key or time.time() < self.blocked_until:
            return {}
        known = self.memory.fresh(name)
        if known:
            return known.value
        reply = self._get(
            f"{ITEM_URL}?market_hash_name={urllib.parse.quote(name)}&markets={MARKETS}&key={urllib.parse.quote(self.api_key, safe='')}", name
        )
        if isinstance(reply.data, dict):
            now = datetime.utcnow()
            return self.memory.save(name, self._read(reply.data, now), now)
        if reply.status in (402, 429):
            self.blocked_until = time.time() + BLOCK_SECONDS
            log.warning("[Steamwebapi] HTTP %s: límite diario alcanzado o plan restringido. En pausa 24 horas.", reply.status)
        else:
            self._warn(reply, name)
        return self.memory.last(name) or {}

    def _read(self, data: dict, now: datetime) -> dict[str, Price]:
        currency = str(data.get("currency") or "USD").upper()
        if currency not in ("USD", "EUR"):
            log.warning("[Steamwebapi] Precio en %s: no se usa, solo se convierten dólares.", currency)
            return {}
        found: dict[str, Price] = {}

        def add(market: str, raw: Any) -> None:
            amount = parse_price(str(raw)) if raw is not None else None
            if amount and amount > 0:
                found[market] = Price(amount, currency, self.id, now)

        add("steam", next((data[f] for f in STEAM_FIELDS if data.get(f)), None))

        # Según el plan, los demás mercados vienen en uno u otro de estos campos
        others = list(data["pricereal"].items()) if isinstance(data.get("pricereal"), dict) else []
        markets = data.get("markets") or data.get("marketplaces") or data.get("sellers")
        if isinstance(markets, dict):
            others += [(key, value.get("price") if isinstance(value, dict) else value) for key, value in markets.items()]
        others += [(key.removeprefix("pricereal_"), value) for key, value in data.items() if key.startswith("pricereal_")]
        for key, value in others:
            market = canonical_market_name(key)
            if key and not is_excluded_market(key) and not is_excluded_market(market):
                add(market, value)
        return found
