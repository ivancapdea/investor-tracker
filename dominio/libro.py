"""
El libro de movimientos. Cada operación es un movimiento que ya no cambia; las compras y las ventas no se guardan:
se calculan leyéndolo.

- purchase: una compra. Su id es también el de la compra (lot_id) en todos sus movimientos.
- sale: una venta de unidades de esa compra.
- correction: sustituye todos los datos de la compra o la venta a la que apunta. Vale la última.
- void: anula otro movimiento. Anular una compra la manda a la papelera; anular esa anulación la restaura.
"""

from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal, localcontext
from typing import Iterable, NamedTuple, Optional

from dominio.compras import unit_cost_eur, usd_price
from dominio.decimales import LOSSLESS, exact, same_when_sent, shown
from dominio.errores import Conflict, Invalid
from dominio.valoracion import percentage

ZERO = Decimal(0)
KINDS = ("purchase", "sale", "correction", "void")
# La base ya los admite, para no rehacer la tabla cuando se programen
RESERVED_KINDS = ("deposit", "withdrawal", "transfer", "swap")


@dataclass(frozen=True, kw_only=True, slots=True)
class Movement:
    id: str
    kind: str
    lot_id: str
    asset_type: str  # 'crypto' o 'skin'
    recorded_at: datetime  # UTC
    target_id: Optional[str] = None  # lo que corrige o anula
    group_id: Optional[str] = None  # une los movimientos de una misma acción
    operation_on: Optional[str] = None  # día de la operación en hora local, 'YYYY-MM-DD'
    operation_at: Optional[datetime] = None  # instante en UTC, si se conoce
    coin_id: Optional[str] = None
    symbol: Optional[str] = None
    market_hash_name: Optional[str] = None
    wear: Optional[str] = None
    float_value: Optional[float] = None
    quantity: Optional[Decimal] = None
    unit_price: Optional[Decimal] = None  # en currency, como lo escribió el usuario
    currency: Optional[str] = None  # 'USD' o 'EUR'
    fee_eur: Decimal = ZERO  # comisión total de la operación
    fx_rate: Optional[Decimal] = None  # cambio USD->EUR aplicado
    fx_source: Optional[str] = None  # 'historical', 'current', 'estimated' o 'migration'
    origin: str = "user"
    external_id: Optional[str] = None


class Result(NamedTuple):
    """Una venta en EUR."""

    unit_cost: Decimal
    unit_price: Decimal
    fees: Decimal  # de compra y de venta, ya descontadas del beneficio
    pnl: Decimal
    pnl_percentage: Decimal


@dataclass(frozen=True, slots=True)
class Sale:
    data: Movement
    purchase: Movement
    buy_fee: Decimal  # parte de la comisión de compra que le corresponde

    @property
    def id(self) -> str:
        return self.data.id

    @property
    def amount(self) -> Decimal | int:
        return _units(self.data)

    def result(self, current_fx: Decimal) -> Result:
        unit_cost, unit_price = _price_eur(self.purchase, current_fx), _price_eur(self.data, current_fx)
        cost = unit_cost * self.data.quantity + self.buy_fee
        pnl = unit_price * self.data.quantity - self.data.fee_eur - cost
        return Result(unit_cost, unit_price, self.buy_fee + self.data.fee_eur, pnl, percentage(pnl, cost))


@dataclass(frozen=True, slots=True)
class Lot:
    """Una compra, con sus ventas y lo que queda de ella."""

    data: Movement
    version: str  # id de su último movimiento: cambia con cualquier operación sobre ella
    sales: tuple[Sale, ...]
    amount: Decimal | int
    fee_eur: Decimal
    trashed: Optional[Movement]  # la anulación que la tiene en la papelera

    @property
    def id(self) -> str:
        return self.data.id

    @property
    def asset_type(self) -> str:
        return self.data.asset_type

    @property
    def coin_id(self) -> Optional[str]:
        return self.data.coin_id

    @property
    def symbol(self) -> Optional[str]:
        return self.data.symbol

    @property
    def market_hash_name(self) -> Optional[str]:
        return self.data.market_hash_name

    @property
    def wear(self) -> Optional[str]:
        return self.data.wear

    @property
    def float_value(self) -> Optional[float]:
        return self.data.float_value

    @property
    def buy_date(self) -> Optional[str]:
        return self.data.operation_on

    @property
    def buy_fx_rate(self) -> Optional[Decimal]:
        return self.data.fx_rate

    @property
    def buy_fx_estimated(self) -> bool:
        return self.data.fx_source == "estimated"

    @property
    def paid_price_eur(self) -> Optional[Decimal]:
        """Precio unitario de una moneda comprada en euros: no depende del cambio ni de la fecha."""
        return self.data.unit_price if self.asset_type == "crypto" and self.data.currency == "EUR" else None

    @property
    def buy_price(self) -> Decimal:
        """Precio unitario: en dólares en las monedas y en euros en las skins."""
        return self.buy_price_at(None)

    def buy_price_at(self, current_fx: Optional[Decimal]) -> Decimal:
        rate = self.data.fx_rate or current_fx
        return exact(usd_price(self.paid_price_eur, rate)) if self.paid_price_eur is not None and rate else self.data.unit_price

    def cost_eur(self, current_fx: Decimal) -> Decimal:
        """Coste unitario, sin comisión."""
        return _price_eur(self.data, current_fx)


def read(movements: Iterable[Movement]) -> dict[str, Lot]:
    """Todas las compras del libro por su id, también las de la papelera. movements, en el orden en que se guardaron."""
    movements = list(movements)
    _check_links(movements)
    voids: dict[str, Movement] = {}
    for m in reversed(movements):  # una anulación puede estar anulada por otra posterior
        if m.kind == "void" and m.id not in voids:
            voids.setdefault(m.target_id, m)
    corrections = {m.target_id: m for m in movements if m.kind == "correction" and m.id not in voids}
    versions = {m.lot_id: m.id for m in movements}

    def current(m: Movement) -> Movement:
        fixed = corrections.get(m.id)
        if not fixed:
            return m
        return replace(fixed, id=m.id, kind=m.kind, target_id=None, group_id=m.group_id, recorded_at=m.recorded_at,
                       origin=m.origin, external_id=m.external_id)

    sales = defaultdict(list)
    for m in movements:
        if m.kind == "sale" and m.id not in voids:
            sales[m.lot_id].append(current(m))
    return {
        m.id: _lot(current(m), sales[m.id], versions[m.id], voids.get(m.id)) for m in movements if m.kind == "purchase"
    }


def _lot(purchase: Movement, sold: list[Movement], version: str, trashed: Optional[Movement]) -> Lot:
    sales = []
    with localcontext(LOSSLESS):
        gone, taken = ZERO, ZERO
        for sale in sold:
            gone += sale.quantity
            # Reparto de lo acumulado, no de cada venta: así las partes suman siempre el total
            reached = exact(purchase.fee_eur * gone / purchase.quantity) if gone != purchase.quantity else purchase.fee_eur
            sales.append(Sale(sale, purchase, reached - taken))
            taken = reached
        amount, fee = purchase.quantity - gone, purchase.fee_eur - taken
    return Lot(purchase, version, tuple(sales), int(amount) if purchase.asset_type == "skin" else amount, fee, trashed)


def _check_links(movements: list[Movement]) -> None:
    lots, known = set(), {}
    for m in movements:
        if m.kind not in KINDS:
            raise Invalid(f"El libro tiene un movimiento de un tipo que esta versión no conoce: {m.kind}.")
        if m.kind == "purchase":
            lots.add((m.id, m.asset_type))
        if (m.lot_id, m.asset_type) not in lots or (m.kind == "purchase") != (m.lot_id == m.id):
            raise Invalid("El libro tiene un movimiento sin su compra.")
        target = known.get((m.lot_id, m.target_id))
        if m.kind == "void" and not target or m.kind == "correction" and target not in ("purchase", "sale"):
            raise Invalid("El libro corrige o anula un movimiento que no existe.")
        known[m.lot_id, m.id] = m.kind


def check(lot: Lot) -> None:
    """Reglas que cumple cualquier compra. Se comprueban con el movimiento nuevo antes de guardarlo."""
    if lot.amount < 0:
        raise Invalid("No se pueden vender más unidades de las compradas.")
    if lot.trashed and lot.sales:
        raise Invalid("Una compra con ventas no puede estar en la papelera.")
    for sale in lot.sales:
        if any(m.currency == "USD" and not m.fx_rate for m in (lot.data, sale.data)):
            raise Invalid("Una venta en dólares necesita el cambio de su compra y el suyo: su beneficio no puede variar después.")
        if lot.buy_date and sale.data.operation_on and sale.data.operation_on < lot.buy_date:
            raise Invalid(f"La fecha de compra no puede ser posterior a su venta del {sale.data.operation_on}.")


def check_disposable(lot: Lot) -> None:
    if lot.sales:
        count = "una venta" if len(lot.sales) == 1 else f"{len(lot.sales)} ventas"
        raise Conflict(
            f"Esta compra tiene {count} y no se puede eliminar: deshaz antes las ventas en «Operaciones cerradas». "
            "Si solo tiene un dato mal, edítala."
        )


def void(target: Movement, *, id: str, recorded_at: datetime, group_id: Optional[str] = None) -> Movement:
    return Movement(id=id, kind="void", lot_id=target.lot_id, target_id=target.id, asset_type=target.asset_type,
                    recorded_at=recorded_at, group_id=group_id)


def whole_purchase(lot: Lot, amount: Decimal, fee_eur: Decimal) -> tuple[Decimal, Decimal]:
    """
    Unidades y comisión de la compra entera para que queden esas, sin tocar lo vendido. Un valor que la página
    devuelve igual que lo recibió no cambia nada: puede tener menos cifras.
    """
    same_amount, same_fee = same_when_sent(amount, lot.amount), same_when_sent(fee_eur, lot.fee_eur)
    if same_amount and same_fee:
        return lot.data.quantity, lot.data.fee_eur
    fee_eur = lot.fee_eur if same_fee else fee_eur
    with localcontext(LOSSLESS):
        sold = lot.data.quantity - lot.amount
        amount = lot.amount if same_amount else amount
        quantity = lot.data.quantity if same_amount else amount + sold
        return quantity, exact(fee_eur * quantity / amount) if sold else fee_eur


class SalesChange(NamedTuple):
    """Beneficio total de las ventas de una compra antes y después de corregirla, en EUR."""

    count: int
    before: Decimal
    after: Decimal


def sales_change(before: Lot, after: Lot, current_fx: Decimal) -> Optional[SalesChange]:
    """None si no tiene ventas o su beneficio, tal como se enseña, no cambia."""
    old, new = ([s.result(current_fx).pnl for s in lot.sales] for lot in (before, after))
    if [shown(p) for p in old] == [shown(p) for p in new]:
        return None
    return SalesChange(len(new), sum(old, ZERO), sum(new, ZERO))


def _units(m: Movement) -> Decimal | int:
    return int(m.quantity) if m.asset_type == "skin" else m.quantity


def _price_eur(m: Movement, current_fx: Decimal) -> Decimal:
    return m.unit_price if m.currency == "EUR" else unit_cost_eur(m.unit_price, m.fx_rate, current_fx)
