"""
El libro de movimientos. Cada operación es un movimiento que ya no cambia; las compras y las ventas no se guardan:
se calculan leyéndolo.

- purchase: una compra. Su id es también el de la compra (lot_id) en todos sus movimientos.
- sale: una venta de unidades de esa compra.
- deposit y withdrawal: dinero que entra en las cuentas que sigue la aplicación o que sale de ellas. No es una compra ni
  una venta; su id es también su lot_id.
- correction: sustituye todos los datos del movimiento al que apunta. Vale la última.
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
from dominio.rentabilidad import Crossing
from dominio.valoracion import percentage

ZERO = Decimal(0)
FLOW_KINDS = ("deposit", "withdrawal")
KINDS = ("purchase", "sale", "correction", "void", *FLOW_KINDS)
# La base ya los admite, para no rehacer la tabla cuando se programen
RESERVED_KINDS = ("transfer", "swap")
# De dónde viene o adónde va el dinero: el banco o una tarjeta, una cartera propia que la aplicación no sigue, un pago
# personal o no se sabe. En una compra o una venta de criptomonedas, vacío es el saldo que ya había en la cuenta
COUNTERPARTIES = ("bank", "own_wallet", "spending", "unknown")


@dataclass(frozen=True, kw_only=True, slots=True)
class Movement:
    id: str
    kind: str
    lot_id: str
    asset_type: str  # 'crypto', 'skin' o, en una entrada o salida de dinero, 'cash'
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
    counterparty: Optional[str] = None  # uno de COUNTERPARTIES
    location: Optional[str] = None  # cuenta en la que entra o de la que sale
    note: Optional[str] = None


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
    state = _resolve(movements)
    sales = defaultdict(list)
    for m in state.standing("sale"):
        sales[m.lot_id].append(m)
    return {m.id: _lot(m, sales[m.id], state.versions[m.id], state.voids.get(m.id)) for m in state.opened("purchase")}


@dataclass(frozen=True, slots=True)
class CashFlow:
    """Dinero que entra en las cuentas que sigue la aplicación, o que sale de ellas."""

    data: Movement
    version: str
    trashed: Optional[Movement]

    @property
    def id(self) -> str:
        return self.data.id

    def unit_eur(self, current_fx: Decimal) -> Decimal:
        return _price_eur(self.data, current_fx)

    def eur(self, current_fx: Decimal) -> Decimal:
        """Lo que valía ese día: positivo si entra y negativo si sale."""
        amount = self.unit_eur(current_fx) * self.data.quantity
        return amount if self.data.kind == "deposit" else -amount


def read_flows(movements: Iterable[Movement]) -> dict[str, CashFlow]:
    """Todas las entradas y salidas de dinero por su id, también las de la papelera."""
    state = _resolve(movements)
    return {m.id: CashFlow(m, state.versions[m.id], state.voids.get(m.id)) for m in state.opened(*FLOW_KINDS)}


def crossings(lots: Iterable[Lot], flows: Iterable[CashFlow], current_fx: Decimal) -> tuple[list[Crossing], list[Crossing]]:
    """
    El dinero que ha cruzado la frontera por las criptomonedas y por las skins. El saldo de Steam queda fuera: cada skin
    se paga desde fuera y lo que da su venta sale. Una criptomoneda solo, si se pagó con dinero nuevo o se cobró en el banco.
    """
    crypto, skins = [], []
    for lot in lots:
        if lot.trashed:
            continue
        found, always = (skins, True) if lot.asset_type == "skin" else (crypto, False)
        if always or lot.data.counterparty:
            paid = lot.cost_eur(current_fx) * lot.data.quantity + lot.data.fee_eur
            found.append(Crossing(lot.buy_date, paid, lot.data.counterparty != "unknown"))
        for sale in lot.sales:
            if always or sale.data.counterparty:
                received = _price_eur(sale.data, current_fx) * sale.data.quantity - sale.data.fee_eur
                found.append(Crossing(sale.data.operation_on, -received, sale.data.counterparty != "unknown"))
    crypto += [Crossing(f.data.operation_on, f.eur(current_fx), f.data.counterparty != "unknown") for f in flows if not f.trashed]
    return crypto, skins


class _Resolved(NamedTuple):
    """El libro con sus correcciones y anulaciones ya aplicadas."""

    movements: list[Movement]
    corrections: dict[str, Movement]
    voids: dict[str, Movement]
    versions: dict[str, str]

    def opened(self, *kinds: str) -> list[Movement]:
        """Los de esos tipos con sus datos actuales, también los anulados."""
        return [self._current(m) for m in self.movements if m.kind in kinds]

    def standing(self, kind: str) -> list[Movement]:
        return [m for m in self.opened(kind) if m.id not in self.voids]

    def _current(self, m: Movement) -> Movement:
        fixed = self.corrections.get(m.id)
        if not fixed:
            return m
        return replace(fixed, id=m.id, kind=m.kind, target_id=None, group_id=m.group_id, recorded_at=m.recorded_at,
                       origin=m.origin, external_id=m.external_id)


def _resolve(movements: Iterable[Movement]) -> _Resolved:
    movements = list(movements)
    _check_links(movements)
    voids: dict[str, Movement] = {}
    for m in reversed(movements):  # una anulación puede estar anulada por otra posterior
        if m.kind == "void" and m.id not in voids:
            voids.setdefault(m.target_id, m)
    corrections = {m.target_id: m for m in movements if m.kind == "correction" and m.id not in voids}
    versions = {m.lot_id: m.id for m in movements}
    return _Resolved(movements, corrections, voids, versions)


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
    opened, known = {}, {}
    for m in movements:
        if m.kind not in KINDS:
            raise Invalid(f"El libro tiene un movimiento de un tipo que esta versión no conoce: {m.kind}.")
        opens = m.kind == "purchase" or m.kind in FLOW_KINDS
        if opens:
            if (m.asset_type == "cash") != (m.kind in FLOW_KINDS):
                raise Invalid("El libro tiene un movimiento de un tipo que no corresponde a su activo.")
            opened[m.id, m.asset_type] = m.kind
        origin = opened.get((m.lot_id, m.asset_type))
        if not origin or opens != (m.lot_id == m.id) or m.kind == "sale" and origin != "purchase":
            raise Invalid("El libro tiene un movimiento sin su compra.")
        target = known.get((m.lot_id, m.target_id))
        if m.kind == "void" and not target or m.kind == "correction" and target in (None, "correction", "void"):
            raise Invalid("El libro corrige o anula un movimiento que no existe.")
        known[m.lot_id, m.id] = m.kind


def check(lot: Lot | CashFlow) -> None:
    """Reglas que cumple cualquier compra. Se comprueban con el movimiento nuevo antes de guardarlo."""
    if isinstance(lot, CashFlow):
        return  # sus datos no dependen de otros movimientos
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
