"""Una compra: unidades, coste unitario y cuándo dos registros son la misma."""

from decimal import Decimal
from typing import Mapping, Optional

from dominio.decimales import same_when_sent
from dominio.errores import Invalid

# Condiciones de una compra: si cambian, ya no es la que se vendió. Las unidades y la comisión no cuentan.
# Las ventas ya guardadas no tendrán una condición que se añada aquí. Y una columna nueva de la compra se
# perderá al recrearla si no se añade también a undo_data (casos_de_uso/vender.py), a schemas.py y a exports.py
CONDITIONS = {
    "crypto": ("coin_id", "symbol", "buy_price", "paid_price_eur", "buy_fx_rate", "buy_fx_estimated", "buy_date"),
    "skin": ("market_hash_name", "wear", "float_value", "buy_price", "buy_date"),
}


def whole_units(amount: Decimal) -> int:
    """Las skins son indivisibles: rechaza decimales en lugar de truncarlos."""
    if amount != int(amount) or amount < 1:
        raise Invalid("La cantidad para skins debe ser un número entero mayor o igual a 1.")
    return int(amount)


def unit_cost_eur(price_usd: Decimal, buy_fx_rate: Optional[Decimal], current_fx_rate: Decimal) -> Decimal:
    """Coste unitario en EUR con el cambio del día de la compra o, si no se guardó, el actual."""
    return price_usd * (buy_fx_rate or current_fx_rate)


def usd_price(paid_eur: Decimal, fx_rate: Decimal) -> Decimal:
    """Equivalente en dólares de un precio pagado en euros."""
    return paid_eur / fx_rate


def same_purchase(kind: str, now: Mapping, before: Mapping) -> bool:
    """True si una compra conserva las condiciones que tenía antes."""
    # La app rellena sola el cambio que falta: entonces no indica que se haya editado
    ignore_fx = kind == "crypto" and not (now["buy_fx_rate"] and before["buy_fx_rate"])

    def same(field: str) -> bool:
        a, b = now[field], before[field]
        if isinstance(a, (Decimal, float)) and isinstance(b, (Decimal, float)):
            return same_when_sent(a, b)
        return a == b or (a in (None, "") and b in (None, ""))

    return all(same(f) for f in CONDITIONS[kind] if not (ignore_fx and f.startswith("buy_fx_")))
