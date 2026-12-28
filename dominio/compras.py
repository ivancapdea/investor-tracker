"""Una compra: unidades, coste unitario y cuándo dos registros son la misma."""

import math
from typing import Mapping, Optional

from dominio.errores import Invalid

# Condiciones de una compra: si cambian, ya no es la que se vendió. Las unidades y la comisión no cuentan.
# Las ventas ya guardadas no tendrán una condición que se añada aquí. Y una columna nueva de la compra se
# perderá al recrearla si no se añade también a undo_data (casos_de_uso/vender.py), a schemas.py y a exports.py
CONDITIONS = {
    "crypto": ("coin_id", "symbol", "buy_price", "paid_price_eur", "buy_fx_rate", "buy_fx_estimated", "buy_date"),
    "skin": ("market_hash_name", "wear", "float_value", "buy_price", "buy_date"),
}


def whole_units(amount: float) -> int:
    """Las skins son indivisibles: rechaza decimales en lugar de truncarlos."""
    if amount != int(amount) or amount < 1:
        raise Invalid("La cantidad para skins debe ser un número entero mayor o igual a 1.")
    return int(amount)


def unit_cost_eur(price_usd: float, buy_fx_rate: Optional[float], current_fx_rate: float) -> float:
    """Coste unitario en EUR con el cambio del día de la compra o, si no se guardó, el actual."""
    return price_usd * (buy_fx_rate or current_fx_rate)


def usd_price(paid_eur: float, fx_rate: float) -> float:
    """Equivalente en dólares de un precio pagado en euros."""
    return paid_eur / fx_rate


def same_purchase(kind: str, now: Mapping, before: Mapping) -> bool:
    """True si una compra conserva las condiciones que tenía antes."""
    # La app rellena sola el cambio que falta: entonces no indica que se haya editado
    ignore_fx = kind == "crypto" and not (now["buy_fx_rate"] and before["buy_fx_rate"])
    # El formulario devuelve el precio de las skins con 10 decimales
    tolerance = 0 if kind == "crypto" else 1e-10

    def same(field: str) -> bool:
        a, b = now[field], before[field]
        if isinstance(a, float) and isinstance(b, float):
            return math.isclose(a, b, abs_tol=tolerance)
        return a == b or (a in (None, "") and b in (None, ""))

    return all(same(f) for f in CONDITIONS[kind] if not (ignore_fx and f.startswith("buy_fx_")))
