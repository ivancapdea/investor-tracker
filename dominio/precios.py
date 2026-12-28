"""Qué precio de una skin se da por bueno y cuál se usa para valorarla."""

from datetime import datetime, timedelta
from itertools import combinations
from statistics import median
from typing import Collection, Iterable, Mapping, Optional

ANOMALY_RATIO = 1 / 0.15             # Bajar más de un 85 %, o subir en la misma proporción (×6,7)
ANOMALY_CONFIRM_SECONDS = 1800       # La segunda lectura debe llegar al menos 30 minutos después
ANOMALY_CONFIRM_TOLERANCE = 0.5      # y parecerse a la primera (±50%)
PRICE_MAX_AGE = timedelta(days=7)    # Sin confirmarse en este plazo, un precio de CSFloat cede ante otro reciente


def is_abrupt(price: float, reference: float) -> bool:
    return max(price, reference) / min(price, reference) > ANOMALY_RATIO


def filter_anomaly(
    new_price: float,
    last_price: Optional[float],
    pending: Optional[dict] = None,
    others: Iterable[Optional[float]] = (),
    *,
    now: float,
) -> tuple[Optional[float], Optional[dict]]:
    """
    Retiene una lectura muy distinta del último precio guardado: puede ser un anuncio absurdo o un
    error de la API. others son los precios del mismo artículo en los demás mercados.

    - Si los hay, la lectura solo se acepta si se parece a alguno. Que se repita no la confirma: el
      mismo anuncio seguiría ahí.
    - Si no los hay, se acepta cuando otra lectura parecida llega al menos 30 minutos después.
    - La primera lectura de un mercado se compara solo con los demás. Si ninguno coincide con otro, no
      se sabe cuál falla: se acepta la más barata, para no inflar la cartera.

    Retorna (precio, lectura_pendiente). Mientras se retiene, el precio es el guardado (None en la
    primera lectura). La lectura pendiente es None si no queda nada por confirmar.
    """
    has_last = last_price is not None and last_price > 0
    if has_last and not is_abrupt(new_price, last_price):
        return new_price, None

    others = [p for p in others if p and p > 0]
    if any(not is_abrupt(new_price, p) for p in others):
        return new_price, None
    if not has_last:
        no_agreement = all(is_abrupt(a, b) for a, b in combinations(others, 2))
        if not others or (no_agreement and new_price < min(others)):
            return new_price, None

    similar = bool(pending) and (
        abs(new_price - pending["price"]) / pending["price"] <= ANOMALY_CONFIRM_TOLERANCE
    )
    if not others and similar and now - pending["first_seen"] >= ANOMALY_CONFIRM_SECONDS:
        return new_price, None
    return last_price if has_last else None, pending if similar else {"price": new_price, "first_seen": now}


def expired_markets(dates: Mapping[str, datetime], now: datetime) -> set[str]:
    """Mercados que llevan más de PRICE_MAX_AGE sin confirmar su precio. dates: última respuesta de cada uno."""
    return {market for market, answered in dates.items() if now - answered > PRICE_MAX_AGE}


def pick_skin_price(
    csfloat: Optional[float],
    steam: Optional[float],
    external: Optional[Mapping[str, float]],
    skinport: Optional[float] = None,
    expired: Collection[str] = (),
) -> tuple[float, str]:
    """
    Precio de valoración y su origen: CSFloat > Steam > mediana de mercados externos > Skinport.
    La mediana evita que un único anuncio caro infle la cartera. Un precio antiguo de CSFloat (nadie
    lo vende allí) solo se usa si ningún otro mercado tiene uno reciente.
    """
    external = external or {}
    if csfloat and csfloat > 0:
        if "csfloat" in expired:
            price, source = pick_skin_price(
                None,
                None if "steam" in expired else steam,
                {name: price for name, price in external.items() if name not in expired},
                None if "Skinport" in expired else skinport,
            )
            if price > 0:
                return price, source
        return csfloat, "csfloat"
    if steam and steam > 0:
        return steam, "steam"
    prices = [v for v in external.values() if v and v > 0]
    if prices:
        return round(median(prices), 2), "external"
    if skinport and skinport > 0:
        return skinport, "external"
    return 0.0, "none"
