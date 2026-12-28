"""Sustituir toda la cartera por el contenido de una copia."""

import json
from datetime import datetime, timezone
from typing import NamedTuple, Optional

from sqlalchemy.exc import IntegrityError

from api_manager import get_usd_to_eur_rate
from database import (
    SessionLocal,
    CryptoInvestment,
    SkinInvestment,
    StablecoinBalance,
    RealizedTrade,
    PortfolioSnapshot,
    PriceAlert,
    PriceHistory,
    backup_database,
)
from dominio.decimales import json_number
from dominio.errores import Invalid
from schemas import CopiaSeguridad


class Restored(NamedTuple):
    previous_backup: Optional[str]  # archivo con lo que había antes
    warning: Optional[str]


def _utc(value: datetime) -> datetime:
    """SQLite guarda UTC sin zona."""
    return value.astimezone(timezone.utc).replace(tzinfo=None) if value.tzinfo else value


def _to_columns(row) -> dict:
    """Pasa una fila validada al formato de SQLite: fechas ISO y datetimes UTC sin zona."""
    values = row.model_dump()
    for field in ("buy_date", "date", "day"):
        if values.get(field):
            values[field] = values[field].isoformat()
    for field in ("prices_updated_at", "sold_at", "created_at"):
        if values.get(field):
            values[field] = _utc(values[field])
    return values


def restore_backup(copy: CopiaSeguridad) -> Restored:
    """
    Sustituye toda la cartera por la copia. Antes guarda la base actual en backups/. Se aplica completa
    o no se aplica.
    """
    fx_rate = copy.usd_eur_rate or get_usd_to_eur_rate()

    rows = []
    for c in copy.crypto_investments:
        values = _to_columns(c)
        if values["buy_fx_rate"] is None:  # copias anteriores a esta versión
            values.update(buy_fx_rate=fx_rate, buy_fx_estimated=True)
        rows.append(CryptoInvestment(**values))
    for s in copy.skin_investments:
        values = _to_columns(s)
        external, dates = values.pop("external_prices"), values.pop("price_dates")
        rows.append(SkinInvestment(
            **values,
            external_prices_json=json.dumps(external, default=json_number) if external else None,
            price_dates_json=json.dumps({market: _utc(day).isoformat() for market, day in dates.items()}) if dates else None,
        ))
    for t in copy.realized_trades:
        values = _to_columns(t)
        del values["undo"]
        rows.append(RealizedTrade(**values, undo_json=json.dumps(_to_columns(t.undo), default=json_number) if t.undo else None))
    rows += [PortfolioSnapshot(**_to_columns(p)) for p in copy.portfolio_snapshots]
    rows += [StablecoinBalance(**_to_columns(b)) for b in copy.stablecoin_balances or []]
    replaced = [CryptoInvestment, SkinInvestment, RealizedTrade, PortfolioSnapshot, StablecoinBalance]
    if copy.price_history is not None:
        rows += [PriceHistory(**_to_columns(p)) for p in copy.price_history]
        replaced.append(PriceHistory)
    if copy.price_alerts is not None:
        rows += [PriceAlert(**_to_columns(a)) for a in copy.price_alerts]
        replaced.append(PriceAlert)

    warning = None
    backup = backup_database("pre_restauracion")
    try:
        with SessionLocal.begin() as session:
            if copy.stablecoin_balances is None and session.query(StablecoinBalance.id).first():
                warning = "Esta copia es anterior a las monedas estables: se han quitado las que tenías. Añádelas si siguen siendo tuyas."
            for model in replaced:
                session.query(model).delete()
            session.add_all(rows)
    except IntegrityError:
        raise Invalid("La copia contiene registros repetidos. No se ha modificado nada.")

    return Restored(backup.name if backup else None, warning)
