"""CoinGecko: precio, variación e histórico de las criptomonedas. API pública, sin clave."""
import time
import urllib.parse
from datetime import datetime
from typing import Iterable, NamedTuple, Optional

from proveedores.cliente import DailyPrices, Price, Provider, Reply, utc_day
from registro import log

API = "https://api.coingecko.com/api/v3"
BLOCK_SECONDS = 60  # espera tras un HTTP 429

# ID oficial de los tickers y nombres más comunes: un ticker puede ser de varias monedas
VERIFIED_CG_MAP: dict[str, str] = {
    "BTC": "bitcoin",
    "BITCOIN": "bitcoin",
    "ETH": "ethereum",
    "ETHEREUM": "ethereum",
    "LINK": "chainlink",
    "CHAINLINK": "chainlink",
    "RUNE": "thorchain",
    "THORCHAIN": "thorchain",
    "DOT": "polkadot",
    "POLKADOT": "polkadot",
    "XRP": "ripple",
    "RIPPLE": "ripple",
    "HBAR": "hedera-hashgraph",
    "HEDERA": "hedera-hashgraph",
    "DAG": "constellation-labs",
    "CONSTELLATION": "constellation-labs",
    "CONSTELLATION-LABS": "constellation-labs",
    "VRA": "verasity",
    "VERASITY": "verasity",
    "SONIC": "sonic-3",
    "SONIC-3": "sonic-3",
    "FTM": "fantom",
    "FANTOM": "fantom",
    "NEAR": "near",
    "AVAX": "avalanche-2",
    "AVALANCHE": "avalanche-2",
    "RENDER": "render-token",
    "RNDR": "render-token",
    "ONDO": "ondo-finance",
    "XLM": "stellar",
    "STELLAR": "stellar",
    "ASTER": "aster-2",
    "ASTER-2": "aster-2",
    "HYPE": "hyperliquid",
    "HYPERLIQUID": "hyperliquid",
    "SOL": "solana",
    "ADA": "cardano",
    "DOGE": "dogecoin",
    "BNB": "binancecoin",
    "SUI": "sui",
    "MATIC": "matic-network",
    "POL": "polygon-ecosystem-token",
}


class CoinPrice(NamedTuple):
    """Falta una de las dos monedas si CoinGecko no la da."""

    usd: Optional[Price]
    eur: Optional[Price]
    change_24h: Optional[float]  # variación en EUR, %


class CoinGecko(Provider):
    id, name = "coingecko", "CoinGecko"

    def __init__(self, *args, **options):
        super().__init__(*args, **options)
        self.blocked_until = 0.0

    @property
    def _is_blocked(self) -> bool:
        return time.time() < self.blocked_until

    def _check_limit(self, reply: Reply) -> None:
        if reply.status == 429:
            self.blocked_until = time.time() + BLOCK_SECONDS
            log.warning("[CoinGecko] HTTP 429: consultas en pausa %s s.", BLOCK_SECONDS)
        else:
            self._warn(reply)

    def find_id(self, ticker: str) -> Optional[str]:
        """ID de la moneda con ese símbolo exacto o, si no, con ese nombre exacto. Nunca adivina."""
        wanted = ticker.strip().upper()
        if not wanted:
            return None
        reply = self._get(f"{API}/search?query={urllib.parse.quote(wanted)}", wanted, section="Search", pause=0.5)
        self._warn(reply, wanted)
        coins = reply.data.get("coins", []) if isinstance(reply.data, dict) else []
        for field in ("symbol", "name"):
            for coin in coins:
                if str(coin.get(field, "")).strip().upper() == wanted:
                    log.info("[CoinGecko] Descubierto el ID '%s' para '%s'.", coin.get("id"), wanted)
                    return coin.get("id")
        return None

    def prices(self, ids: Iterable[str]) -> Optional[dict[str, CoinPrice]]:
        """
        Precio de cada ID. None si no ha respondido: entonces, que falte una moneda no significa que su ID sea incorrecto.
        """
        wanted = sorted({i.strip() for i in ids if i and i.strip()})
        if not wanted:
            return {}
        if self._is_blocked:
            return None
        reply = self._get(
            f"{API}/simple/price", timeout=12,
            params={"ids": ",".join(wanted), "vs_currencies": "usd,eur", "include_24hr_change": "true"},
        )
        self._check_limit(reply)
        if not isinstance(reply.data, dict):
            return None

        now = datetime.utcnow()

        def price(entry: dict, currency: str) -> Optional[Price]:
            amount = float(entry.get(currency.lower()) or 0)
            return Price(amount, currency, self.id, now) if amount > 0 else None

        found = {}
        for cg_id in wanted:
            entry = reply.data.get(cg_id)
            if isinstance(entry, dict):
                coin = CoinPrice(price(entry, "USD"), price(entry, "EUR"), entry.get("eur_24h_change"))
                if coin.usd or coin.eur:
                    found[cg_id] = coin
        return found

    def long_changes(self, ids: Iterable[str]) -> dict[str, dict]:
        """Variación en EUR (%) a 7 y 30 días: {id: {"7d", "30d"}}. Es un complemento: si falla se pide en el siguiente refresco."""
        ids = sorted(ids)
        if not ids or self._is_blocked:
            return {}
        reply = self._get(
            f"{API}/coins/markets", section="Markets", timeout=12,
            params={"vs_currency": "eur", "ids": ",".join(ids), "price_change_percentage": "7d,30d", "per_page": 250},
        )
        self._check_limit(reply)
        return {
            coin["id"]: {period: coin.get(f"price_change_percentage_{period}_in_currency") for period in ("7d", "30d")}
            for coin in (reply.data if isinstance(reply.data, list) else [])
            if isinstance(coin, dict) and coin.get("id")
        }

    def daily(self, cg_id: str) -> DailyPrices:
        """El último año, el máximo sin cuenta de pago."""
        if self._is_blocked:
            return DailyPrices({}, "EUR")
        reply = self._get(
            f"{API}/coins/{urllib.parse.quote(cg_id, safe='')}/market_chart", section="Chart",
            params={"vs_currency": "eur", "days": 365, "interval": "daily"},
        )
        self._check_limit(reply)
        points = reply.data.get("prices") if isinstance(reply.data, dict) else None
        return DailyPrices({utc_day(moment / 1000): float(price) for moment, price in points or [] if price}, "EUR")
