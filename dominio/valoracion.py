"""Cuánto costó y cuánto vale una posición o un grupo de ellas."""

from decimal import Decimal
from typing import Iterable, NamedTuple, Optional

ZERO = Decimal(0)


def percentage(part: Decimal, whole: Decimal) -> Decimal:
    return part / whole * 100 if whole > 0 else ZERO


class Valuation(NamedTuple):
    """Importes en EUR."""

    invested: Decimal
    value: Decimal

    @property
    def profit(self) -> Decimal:
        return self.value - self.invested

    @property
    def profit_percentage(self) -> Decimal:
        return percentage(self.profit, self.invested)


def value_position(price_eur: Decimal, unit_cost: Decimal, amount: Decimal | int, fee_eur: Decimal) -> Valuation:
    """Valor de mercado o, mientras no haya cotización, el coste: no saber el precio no es perderlo todo."""
    invested = unit_cost * amount + fee_eur
    return Valuation(invested, price_eur * amount if price_eur > 0 else invested)


def break_even(valuation: Valuation) -> Optional[Decimal]:
    """Cuánto tiene que variar el precio para igualar el coste, en %; None si no costó nada."""
    return percentage(valuation.invested - valuation.value, valuation.value) if valuation.invested > 0 else None


def total(valuations: Iterable[Valuation]) -> Valuation:
    valuations = list(valuations)
    return Valuation(sum((v.invested for v in valuations), ZERO), sum((v.value for v in valuations), ZERO))
