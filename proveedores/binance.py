"""Binance: histórico de criptomonedas. Datos públicos de mercado, sin cuenta ni clave."""
from datetime import date

from proveedores.cliente import DailyPrices, Provider, utc_day, utc_timestamp

KLINES_URL = "https://data-api.binance.vision/api/v3/klines"
MAX_CANDLES = 1000


class Binance(Provider):
    id, name = "binance", "Binance"

    def daily(self, ticker: str, start: date) -> DailyPrices:
        """Cierre de cada día desde start. Cotiza en USDT, que se toma como dólares."""
        prices: dict[str, float] = {}
        since = utc_timestamp(start)
        while True:
            candles = self._get(
                KLINES_URL, ticker,
                params={"symbol": f"{ticker}USDT", "interval": "1d", "startTime": since * 1000, "limit": MAX_CANDLES},
            ).data
            if not isinstance(candles, list) or not candles:
                break
            prices.update({utc_day(candle[0] / 1000): float(candle[4]) for candle in candles})
            if len(candles) < MAX_CANDLES:
                break
            since = candles[-1][0] // 1000 + 86400
        return DailyPrices(prices, "USD")
