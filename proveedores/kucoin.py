"""KuCoin: histórico de criptomonedas. Datos públicos de mercado, sin cuenta ni clave."""
import time
from datetime import date

from proveedores.cliente import DailyPrices, Provider, utc_day, utc_timestamp

CANDLES_URL = "https://api.kucoin.com/api/v1/market/candles"
MAX_CANDLES = 1500


class KuCoin(Provider):
    id, name = "kucoin", "KuCoin"

    def daily(self, ticker: str, start: date) -> DailyPrices:
        """Cierre de cada día desde start. Cotiza en USDT, que se toma como dólares."""
        prices: dict[str, float] = {}
        now = int(time.time())
        page = MAX_CANDLES * 86400
        for since in range(utc_timestamp(start), now, page):
            data = self._get(
                CANDLES_URL, ticker,
                params={"symbol": f"{ticker}-USDT", "type": "1day", "startAt": since, "endAt": min(since + page - 1, now)},
            ).data
            candles = data.get("data") if isinstance(data, dict) else None
            if candles is None:
                break
            prices.update({utc_day(int(candle[0])): float(candle[2]) for candle in candles})
        return DailyPrices(prices, "USD")
