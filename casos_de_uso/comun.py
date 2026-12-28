"""Lo que comparten varias operaciones."""

from datetime import date
from decimal import Decimal
from typing import NamedTuple, Optional

from database import Versioned
from dominio.activos import asset_key
from dominio.decimales import exact
from dominio.errores import Conflict, NotFound
from dominio.libro import Lot
from services import exchange
from services.ledger import held, load_lot
from services.portfolio_service import start_refresh


def get_purchase(session, kind: str, lot_id: str, version: str) -> Lot:
    """La compra, si sigue como la mostraba la página. Para modificarla, dentro de write_session."""
    lot = load_lot(session, lot_id)
    if not lot or lot.asset_type != kind or not held([lot]):
        raise NotFound(f"Inversión {kind} con ID {lot_id} no encontrada.")
    check_version(lot, version, "Esta compra")
    return lot


def check_version(record: Lot | Versioned, version: str, name: str) -> None:
    if record.version != version:
        raise Conflict(
            f"{name} ha cambiado desde que se cargó la página y no se ha modificado. "
            "Cierra la ventana y revisa los datos actuales antes de repetirlo."
        )


def refresh_price(lot: Lot) -> None:
    """Consulta el precio en segundo plano: guardar no depende de las APIs externas."""
    start_refresh("crypto" if lot.asset_type == "crypto" else "skins", keys=[asset_key(lot)], force=True)


class Fx(NamedTuple):
    """Cambio USD->EUR de una operación y de dónde sale: 'historical', 'current' o 'estimated'."""

    rate: Decimal
    source: str
    is_emergency: bool = False  # no se conocía ninguno

    @property
    def estimated(self) -> bool:
        return self.source == "estimated"


def past_fx_rates(days) -> dict[str, Decimal]:
    """Cambio USD->EUR de cada día ya pasado, en una sola consulta."""
    rates = exchange.rates_on(day.isoformat() for day in days if day < date.today())
    return {day: exact(rate) for day, rate in rates.items()}


def fx_rate_for(session, day: Optional[date], rates: Optional[dict[str, Decimal]] = None) -> Fx:
    """Cambio USD->EUR para una fecha, de rates si ya se consultó."""
    if day is not None and day < date.today():
        rate = (past_fx_rates([day]) if rates is None else rates).get(day.isoformat())
        if rate:
            return Fx(rate, "historical")
    # Sin fecha, o sin el cambio de esa fecha, solo queda el último conocido
    exchange.refresh_rate()
    last = exchange.load_rate(session)
    estimated = day is None or day < date.today() or not last.is_recent
    return Fx(last.value, "estimated" if estimated else "current", last.is_emergency)


def fx_warning(fx: Fx, day: Optional[date]) -> Optional[str]:
    if fx.is_emergency:
        return (
            f"No se pudo consultar el cambio USD/EUR y no hay ninguno anterior: se ha usado {fx.rate}, aproximado. "
            "Corrige la operación cuando haya conexión."
        ).replace(".", ",", 1)
    if fx.estimated and day is not None:
        return "No se pudo consultar el cambio USD/EUR de esa fecha: se ha usado uno aproximado."
    return None
