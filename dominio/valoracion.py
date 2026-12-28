"""Cuánto costó y cuánto vale una posición o un grupo de ellas."""

from typing import Iterable, NamedTuple


def percentage(part: float, whole: float) -> float:
    return part / whole * 100.0 if whole > 0 else 0.0


class Valuation(NamedTuple):
    """Importes en EUR."""

    invested: float
    value: float

    @property
    def profit(self) -> float:
        return self.value - self.invested

    @property
    def profit_percentage(self) -> float:
        return percentage(self.profit, self.invested)


def value_position(price_eur: float, unit_cost: float, amount: float, fee_eur: float) -> Valuation:
    """Valor de mercado o, mientras no haya cotización, el coste: no saber el precio no es perderlo todo."""
    invested = unit_cost * amount + fee_eur
    return Valuation(invested, price_eur * amount if price_eur > 0 else invested)


def total(valuations: Iterable[Valuation]) -> Valuation:
    valuations = list(valuations)
    return Valuation(sum(v.invested for v in valuations), sum(v.value for v in valuations))
