"""
Dónde está cada criptomoneda. No se guarda: sale de recorrer en orden las compras, las ventas y los traspasos de una
moneda. Lo que no se ha indicado queda sin ubicar, con el lugar None. La suma de los lugares es siempre lo que queda de
las compras: si una se corrige o se elimina después de moverla, la diferencia se ajusta donde más hay.
"""

from decimal import Decimal, localcontext
from typing import Iterable, Optional

from dominio.decimales import LOSSLESS, exact
from dominio.errores import Invalid
from dominio.libro import ZERO, Lot, Transfer

type Places = dict[Optional[str], Decimal]


def same_place(a: Optional[str], b: Optional[str]) -> bool:
    return (a or "").casefold() == (b or "").casefold()


def balances(lots: Iterable[Lot], transfers: Iterable[Transfer]) -> Places:
    """
    Cuánto hay en cada lugar de una moneda, con todas sus compras y sus traspasos. De más a menos y sin ubicar al final.
    Un lugar escrito con otras mayúsculas es el mismo: vale como se escribió primero.
    """
    lots = [lot for lot in lots if not lot.trashed]
    events = [lot.data for lot in lots] + [t.data for t in transfers if not t.undone] + [s.data for lot in lots for s in lot.sales]
    found: Places = {}
    written: dict[str, str] = {}

    def named(place: Optional[str]) -> Optional[str]:
        return written.setdefault(place.casefold(), place) if place else None

    with localcontext(LOSSLESS):
        for m in sorted(events, key=lambda m: m.recorded_at):
            if m.kind == "purchase":
                _add(found, named(m.location), m.quantity)
                continue
            taken = _take(found, named(m.location), m.quantity)
            if m.kind == "transfer":
                _add(found, named(m.destination), max(taken - (m.quantity - m.received), ZERO))
        difference = sum((lot.amount for lot in lots), ZERO) - sum(found.values(), ZERO)
        if difference < 0:
            _take(found, None, -difference)
        else:
            _add(found, None, difference)
    return dict(sorted(found.items(), key=lambda place: (place[0] is None, -place[1], place[0])))


def is_clean_undo(before: Places, after: Places, undone: Transfer) -> bool:
    """True si deshacer un traspaso solo devuelve lo suyo: lo que llegó no se ha vendido ni movido después."""
    def placed(places: Places) -> dict[str, Decimal]:
        return {place.casefold(): amount for place, amount in places.items() if place is not None}

    data, expected = undone.data, placed(before)
    with localcontext(LOSSLESS):
        for place, change in ((data.destination, -data.received), (data.location, data.quantity)):
            if place:
                expected[place.casefold()] = expected.get(place.casefold(), ZERO) + change
    return {place: amount for place, amount in expected.items() if amount} == placed(after)


def share_fee(lots: Iterable[Lot], fee: Decimal) -> list[tuple[Lot, Decimal]]:
    """
    De qué compras salen las unidades de una comisión: de la más antigua que puede pagarla y conservar algo, que es la
    que carga con su coste. Si ninguna puede sola, de todas en proporción.
    """
    ordered = sorted((lot for lot in lots if lot.amount and not lot.trashed), key=lambda lot: lot.buy_date or "9999")
    for lot in ordered:
        if lot.amount > fee:
            return [(lot, fee)]
    with localcontext(LOSSLESS):
        held = sum((lot.amount for lot in ordered), ZERO)
        if fee >= held:
            raise Invalid("La comisión no puede llevarse todas las unidades.")
        ordered.sort(key=lambda lot: lot.amount)
        shares = [(lot, exact(fee * lot.amount / held)) for lot in ordered[:-1]]
        return [*((lot, share) for lot, share in shares if share), (ordered[-1], fee - sum((share for _, share in shares), ZERO))]


def _add(found: Places, place: Optional[str], amount: Decimal) -> None:
    if amount:
        found[place] = found.get(place, ZERO) + amount


def _take(found: Places, place: Optional[str], amount: Decimal) -> Decimal:
    """Quita unidades de un lugar y, si no bastan, de lo que está sin ubicar y de donde más hay. Retorna las quitadas."""
    missing = amount
    for source in sorted(found, key=lambda name: (name != place, name is not None, -found[name], name or "")):
        taken = min(found[source], missing)
        missing -= taken
        found[source] -= taken
        if not found[source]:
            del found[source]
        if not missing:
            break
    return amount - missing
