"""Cambio USD -> EUR: Frankfurter, con los datos del BCE, y Open ER-API como respaldo. Ninguno necesita clave."""
from datetime import datetime
from typing import Any, Optional

from proveedores.cliente import Price, Provider, positive

FRANKFURTER_URL = "https://api.frankfurter.dev/v1/{period}?from=USD&to=EUR"
OPEN_ER_URL = "https://open.er-api.com/v6/latest/USD"


def _eur(rates: Any) -> float:
    return positive(rates.get("EUR")) if isinstance(rates, dict) else 0.0


class _ExchangeRate(Provider):
    def _latest(self, url: str) -> Optional[Price]:
        """Lo que vale un dólar."""
        reply = self._get(url, timeout=6)
        self._warn(reply)
        rate = _eur(reply.data.get("rates")) if isinstance(reply.data, dict) else 0
        return Price(round(rate, 6), "EUR", self.id, datetime.utcnow()) if rate > 0 else None


class Frankfurter(_ExchangeRate):
    id, name = "frankfurter", "Frankfurter"

    def latest(self) -> Optional[Price]:
        return self._latest(FRANKFURTER_URL.format(period="latest"))

    def daily(self, period: str) -> dict[str, float]:
        """El de cada día hábil de un período ('inicio..fin'). Vacío si falla."""
        for _ in range(2):  # el servicio a veces no acepta la primera conexión
            reply = self._get(FRANKFURTER_URL.format(period=period), period, timeout=6)
            if reply.status:
                break
        self._warn(reply, period)
        rates = reply.data.get("rates") if isinstance(reply.data, dict) else None
        series = {day: _eur(rate) for day, rate in rates.items()} if isinstance(rates, dict) else {}
        return {day: rate for day, rate in series.items() if rate > 0}


class OpenER(_ExchangeRate):
    id, name = "open_er", "Open ER-API"

    def latest(self) -> Optional[Price]:
        return self._latest(OPEN_ER_URL)
