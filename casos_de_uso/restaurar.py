"""Sustituir toda la cartera por el contenido de una copia."""

import json
from datetime import datetime, timezone
from decimal import Decimal
from typing import NamedTuple, Optional

from sqlalchemy.exc import IntegrityError

from database import (
    PortfolioSnapshot,
    PriceAlert,
    PriceHistory,
    Quote,
    SessionLocal,
    StablecoinBalance,
    backup_database,
    write_session,
)
from dominio.decimales import json_number
from dominio.errores import Invalid
from dominio.libro import Movement
from dominio.migracion_v1 import MigrationError, movements_from_v1, quotes_from_v1
from schemas import CopiaAntigua, CopiaSeguridad
from services.exchange import refresh_rate, usd_to_eur
from services.ledger import held, load_flows, load_lots, load_transfers, new_id, replace_ledger


class Restored(NamedTuple):
    previous_backup: Optional[str]  # archivo con lo que había antes
    warning: Optional[str]
    cryptos: int
    skins: int
    sales: int
    snapshots: int


def _current_rate() -> Decimal:
    refresh_rate()
    with SessionLocal() as session:
        return usd_to_eur(session)


def restore_backup(portfolio_id: int, copy: CopiaSeguridad | CopiaAntigua) -> Restored:
    """
    Sustituye toda la cartera por la copia. Antes guarda la base actual en backups/. Se aplica completa
    o no se aplica. Los precios son comunes a todas las carteras: solo se añaden los que faltan.
    """
    if isinstance(copy, CopiaAntigua):
        movements, quotes = _from_old_copy(copy, copy.usd_eur_rate or _current_rate())
    else:
        movements = [Movement(**_to_columns(m)) for m in copy.movements]
        quotes = [_quote_columns(q) for q in copy.quotes]

    rows = [PortfolioSnapshot(**_to_columns(p)) for p in copy.portfolio_snapshots]
    rows += [StablecoinBalance(**_to_columns(b)) for b in copy.stablecoin_balances or []]
    replaced = [PortfolioSnapshot, StablecoinBalance]
    if copy.price_alerts is not None:
        rows += [PriceAlert(**_to_columns(a)) for a in copy.price_alerts]
        replaced.append(PriceAlert)

    warnings = []
    backup = backup_database("pre_restauracion")
    try:
        with write_session(portfolio_id) as session:
            if copy.stablecoin_balances is None and session.query(StablecoinBalance.id).first():
                warnings.append("Esta copia es anterior a las monedas estables: se han quitado las que tenías. Añádelas si siguen siendo tuyas.")
            if getattr(copy, "format", 1) < 3 and load_flows(session):
                warnings.append("Esta copia es anterior a las aportaciones: se han quitado las que tenías apuntadas.")
            if getattr(copy, "format", 1) < 4 and any(not t.undone for t in load_transfers(session)):
                warnings.append("Esta copia es anterior a los traspasos: se ha quitado dónde estaba cada moneda.")
            replace_ledger(session, movements)
            for model in replaced:
                session.query(model).delete()
            session.add_all(rows)
            _add_missing(session, Quote, quotes)
            _add_missing(session, PriceHistory, [_to_columns(p) for p in copy.price_history or []])
            session.flush()
            lots = load_lots(session)
    except IntegrityError:
        raise Invalid("La copia contiene registros repetidos. No se ha modificado nada.")
    active = [lot.asset_type for lot in held(lots)]
    return Restored(
        backup.name if backup else None, " ".join(warnings) or None, active.count("crypto"), active.count("skin"), sum(len(lot.sales) for lot in lots),
        len(copy.portfolio_snapshots),
    )


def _from_old_copy(copy: CopiaAntigua, fx_rate: Decimal) -> tuple[list[Movement], list[dict]]:
    def in_order(records):
        return sorted(records, key=lambda record: record.id)

    cryptos, skins = ([_to_columns(p) for p in in_order(lots)] for lots in (copy.crypto_investments, copy.skin_investments))
    for s, row in zip(in_order(copy.skin_investments), skins):
        row.update(external_prices_json=_as_json(s.external_prices), price_dates_json=_dates_json(s.price_dates), pending_prices_json=None)
    trades = [{**_to_columns(t), "undo": _to_columns(t.undo) if t.undo else None} for t in in_order(copy.realized_trades)]
    try:
        movements, _ = movements_from_v1(cryptos, skins, trades, now=datetime.utcnow(), new_id=new_id, fx_rate=fx_rate)
    except MigrationError as e:
        raise Invalid(f"{e} No se ha modificado nada.")
    return movements, quotes_from_v1(cryptos, skins)


def _add_missing(session, model, rows: list[dict]) -> None:
    keys = [column.name for column in model.__table__.primary_key]
    saved = {tuple(row) for row in session.query(*(getattr(model, key) for key in keys))}
    session.add_all(model(**row) for row in rows if tuple(row[key] for key in keys) not in saved)


def _utc(value: datetime) -> datetime:
    """SQLite guarda UTC sin zona."""
    return value.astimezone(timezone.utc).replace(tzinfo=None) if value.tzinfo else value


def _to_columns(row) -> dict:
    """Pasa una fila validada al formato de SQLite: fechas ISO y datetimes UTC sin zona."""
    def convert(value):
        if isinstance(value, datetime):  # antes que date: también lo es
            return _utc(value)
        return value.isoformat() if hasattr(value, "isoformat") else value

    return {name: convert(value) for name, value in row.model_dump().items()}


def _quote_columns(quote) -> dict:
    values = _to_columns(quote)
    for field in ("external_prices", "price_changes"):
        values[f"{field}_json"] = _as_json(values.pop(field))
    del values["price_dates"]
    return {**values, "price_dates_json": _dates_json(quote.price_dates)}


def _as_json(values: dict) -> Optional[str]:
    return json.dumps(values, default=json_number) if values else None


def _dates_json(dates: dict[str, datetime]) -> Optional[str]:
    return _as_json({market: _utc(day).isoformat() for market, day in dates.items()})
