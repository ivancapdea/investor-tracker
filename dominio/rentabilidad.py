"""
Rentabilidad del dinero puesto. Las cuentas que sigue la aplicación tienen una frontera: solo cuenta lo que la cruza,
en euros del día en que lo hizo. Mover dinero entre esas cuentas no es aportar ni retirar.
"""

import math
from datetime import date
from decimal import Decimal
from typing import Callable, Iterable, Literal, NamedTuple, Optional

from dominio.valoracion import ZERO

# Con menos tiempo, anualizar convierte una subida de una semana en una cifra absurda
MIN_DAYS = 365
# Parte de todo lo movido por debajo de la cual una suma es cero
_NOTHING = 1e-12

# Por qué no hay rentabilidad anual: falta alguna fecha, ha pasado menos de un año o la ecuación no tiene una única solución
type AnnualMissing = Literal["undated", "short", "undefined"]


class Crossing(NamedTuple):
    """Dinero que cruza la frontera."""

    day: Optional[str]  # 'YYYY-MM-DD'
    eur: Decimal  # positivo si entra y negativo si sale
    known: bool = True  # se sabe de dónde viene o adónde va


class RealReturn(NamedTuple):
    contributed: Decimal
    withdrawn: Decimal
    unknown_in: Decimal  # parte de contributed sin origen conocido
    unknown_out: Decimal  # parte de withdrawn sin destino conocido
    value: Decimal
    recorded: Decimal  # ganancia de las compras y ventas que constan en la aplicación
    annual_pct: Optional[float]
    annual_missing: Optional[AnnualMissing]

    @property
    def net(self) -> Decimal:
        return self.contributed - self.withdrawn

    @property
    def result(self) -> Decimal:
        return self.value - self.net

    @property
    def worst_case(self) -> Decimal:
        """Si lo que salió sin destino conocido se hubiera perdido."""
        return self.result - self.unknown_out

    @property
    def unreconciled(self) -> Decimal:
        """Lo que no explican las operaciones registradas: ventas antiguas, comisiones o errores. No se sabe cuál."""
        return self.result - self.recorded


def real_return(crossings: Iterable[Crossing], value: Decimal, recorded: Decimal, today: date) -> RealReturn:
    crossings = list(crossings)

    def added(selected: Iterable[Crossing]) -> Decimal:
        return abs(sum((c.eur for c in selected), ZERO))

    entries, exits = [c for c in crossings if c.eur > 0], [c for c in crossings if c.eur < 0]
    return RealReturn(
        added(entries), added(exits), added(c for c in entries if not c.known), added(c for c in exits if not c.known),
        value, recorded, *annual_rate(crossings, value, today),
    )


def annual_rate(crossings: Iterable[Crossing], value: Decimal, today: date) -> tuple[Optional[float], Optional[AnnualMissing]]:
    """
    El interés anual, en %, con el que las aportaciones habrían dado las retiradas y el valor de hoy (XIRR). Si no se
    puede calcular, el motivo.
    """
    crossings = list(crossings)
    if any(c.day is None for c in crossings):
        return None, "undated"
    flows = [((today - date.fromisoformat(c.day)).days, float(-c.eur)) for c in crossings]
    scale = sum(abs(eur) for _, eur in flows)
    if not scale:
        return None, "undefined"
    if max(days for days, _ in flows) < MIN_DAYS:
        return None, "short"
    flows.append((0, float(value)))

    oldest = max(days for days, _ in flows)

    def worth(growth: float) -> float:
        """
        El signo de lo que sumaría cada movimiento con growth = ln(1 + interés). A la escala del más antiguo si crece y
        del más reciente, que es hoy, si mengua: así ninguna potencia desborda.
        """
        reference = oldest if growth > 0 else 0
        return sum(eur / scale * math.exp(growth * (days - reference) / 365) for days, eur in flows)

    # De -99,99 % a +100.000 % en pasos pequeños: un cambio de signo es una solución
    points = [(growth, worth(growth)) for growth in (step / 50 for step in range(-460, 346))]
    points = [(growth, amount) for growth, amount in points if abs(amount) > _NOTHING]
    crossed = [(a, b) for a, b in zip(points, points[1:]) if (a[1] > 0) != (b[1] > 0)]
    if len(crossed) != 1 or _touches_zero(points, worth):
        return None, "undefined"
    (low, first), (high, _) = crossed[0]
    for _ in range(60):
        middle = (low + high) / 2
        if (worth(middle) > 0) == (first > 0):
            low = middle
        else:
            high = middle
    return (math.exp((low + high) / 2) - 1) * 100, None


def _touches_zero(points: list[tuple[float, float]], worth: Callable[[float], float]) -> bool:
    """Si entre dos puntos del mismo signo la curva llega a cero y vuelve: son soluciones que no se ven por el signo."""
    for (low, before), (_, amount), (high, after) in zip(points, points[1:], points[2:]):
        sign = 1 if amount > 0 else -1
        if not (0 < sign * amount <= min(sign * before, sign * after)):
            continue
        for _ in range(60):
            third = (high - low) / 3
            if sign * worth(low + third) < sign * worth(high - third):
                high -= third
            else:
                low += third
        if sign * worth((low + high) / 2) <= 1e-9:
            return True
    return False
