"""Lo que comparten varias operaciones."""

from datetime import date
from decimal import Decimal
from typing import Optional

from api_manager import get_usd_to_eur_rate, get_usd_to_eur_rates_on, is_usd_to_eur_rate_recent
from database import CryptoInvestment, SkinInvestment, Versioned
from dominio.decimales import exact
from dominio.errores import Conflict, NotFound
from services.portfolio_service import start_refresh

MODELS = {"crypto": CryptoInvestment, "skin": SkinInvestment}


def get_purchase(session, kind: str, item_id: int, version: str) -> CryptoInvestment | SkinInvestment:
    """La compra, si sigue como la mostraba la página. Para modificarla, dentro de write_session."""
    record = session.get(MODELS[kind], item_id)
    if not record:
        raise NotFound(f"Inversión {kind} con ID {item_id} no encontrada.")
    check_version(record, version, "Esta compra")
    return record


def check_version(record: Versioned, version: str, name: str) -> None:
    if record.version != version:
        raise Conflict(
            f"{name} ha cambiado desde que se cargó la página y no se ha modificado. "
            "Cierra la ventana y revisa los datos actuales antes de repetirlo."
        )


def refresh_price(kind: str, item_id: int) -> None:
    """Consulta el precio en segundo plano: guardar no depende de las APIs externas."""
    start_refresh("crypto" if kind == "crypto" else "skins", ids=[item_id], force=True)


def past_fx_rates(days) -> dict[str, Decimal]:
    """Cambio USD->EUR de cada día ya pasado, en una sola consulta."""
    rates = get_usd_to_eur_rates_on(day.isoformat() for day in days if day < date.today())
    return {day: exact(rate) for day, rate in rates.items()}


def fx_rate_for(session, day: Optional[date], rates: Optional[dict[str, Decimal]] = None) -> tuple[Decimal, bool]:
    """Cambio USD->EUR para una fecha, de rates si ya se consultó. Retorna (tasa, es_estimada)."""
    if day is not None and day < date.today():
        rate = (past_fx_rates([day]) if rates is None else rates).get(day.isoformat())
        if rate:
            return rate, False
    # Sin fecha, o sin el cambio de esa fecha, solo queda el último conocido
    rate = get_usd_to_eur_rate(session)
    return rate, day is None or day < date.today() or not is_usd_to_eur_rate_recent(session)


def fx_warning(estimated: bool, day: Optional[date]) -> Optional[str]:
    if estimated and day is not None:
        return "No se pudo consultar el cambio USD/EUR de esa fecha: se ha usado uno aproximado."
    return None
