"""
Alertas de precio. Se comprueban cada vez que termina un refresco de cotizaciones:
- Precio objetivo: el usuario lo fija para un activo y avisa una sola vez, al alcanzarse.
- Movimiento brusco: un activo de la cartera cambia más de un porcentaje en un día.
"""

import json
import threading
from datetime import datetime, timedelta
from decimal import Decimal

from api_manager import get_usd_to_eur_rate
from database import AlertEvent, Portfolio, PriceAlert, portfolio_ids, portfolio_of, portfolio_session, write_session
from dominio.decimales import Number, exact, shown
from registro import log
from services.notifications import notify_windows
from services.portfolio_service import build_active_positions, load_skin_references

DEFAULT_SETTINGS = {"moves_enabled": True, "crypto_pct": 10.0, "skin_pct": 15.0, "windows_enabled": True}
# Un porcentaje grande sobre céntimos no merece un aviso: cambio mínimo en el valor de la cartera
MIN_MOVE_EUR = Decimal(1)
# Cambio mínimo por unidad en skins, el mismo que en la tarjeta «Movimientos de precio»
MIN_SKIN_CHANGE_EUR = Decimal("0.1")
# Un mismo movimiento no se repite en este plazo
MOVE_REPEAT_HOURS = 24
EVENT_RETENTION_DAYS = 90

_check_lock = threading.Lock()


def load_settings(session) -> dict:
    saved = session.get(Portfolio, portfolio_of(session)).alert_settings_json
    return {**DEFAULT_SETTINGS, **(json.loads(saved) if saved else {})}


def save_settings(session, settings: dict) -> None:
    session.get(Portfolio, portfolio_of(session)).alert_settings_json = json.dumps(settings)


def load_assets(session) -> dict[tuple[str, str], dict]:
    """
    Activos de la cartera con cotización, sin repetir los comprados varias veces:
    {(tipo, clave): {"name", "price", "amount", "change", "since"}}.
    """
    references = load_skin_references(session)
    cryptos, skins = build_active_positions(session, get_usd_to_eur_rate(session), references)
    assets = {}
    updated = {}
    for kind, price_field, positions in (
        ("crypto", "current_price_eur", cryptos),
        ("skin", "price_real_eur", skins),
    ):
        for p in positions:
            if p[price_field] <= 0:
                continue
            key = (kind, p["asset_key"])
            asset = assets.setdefault(key, {"amount": 0})
            asset["amount"] += p["amount"]
            # Todas las compras de un activo valen lo mismo: cuenta la cotización más reciente
            if p["prices_updated_at"] and p["prices_updated_at"] < updated.get(key, ""):
                continue
            updated[key] = p["prices_updated_at"] or ""
            asset.update(
                name=p["asset_name"],
                price=p[price_field],
                change=p["price_changes"].get("1d"),
                # Las criptomonedas se comparan con hace 24 h; las skins, con el último día guardado
                since=references.previous_day if kind == "skin" else None,
            )
    return assets


def _reached_targets(session, assets: dict) -> list[AlertEvent]:
    """Convierte en avisos las alertas cuyo precio se ha alcanzado; dejan de estar activas."""
    events = []
    for alert in session.query(PriceAlert).order_by(PriceAlert.id).all():
        asset = assets.get((alert.asset_type, alert.asset_key))
        if not asset:
            continue
        price = asset["price"]
        if price >= alert.target_eur if alert.direction == "up" else price <= alert.target_eur:
            events.append(AlertEvent(
                kind="target",
                asset_type=alert.asset_type,
                asset_key=alert.asset_key,
                asset_name=asset["name"],
                direction=alert.direction,
                price_eur=price,
                target_eur=alert.target_eur,
            ))
            session.delete(alert)
    return events


def _sharp_moves(session, assets: dict, settings: dict) -> list[AlertEvent]:
    if not settings["moves_enabled"]:
        return []
    limit = datetime.utcnow() - timedelta(hours=MOVE_REPEAT_HOURS)
    recent = {
        (e.asset_type, e.asset_key, e.direction)
        for e in session.query(AlertEvent).filter(AlertEvent.kind == "move", AlertEvent.created_at > limit)
    }
    events = []
    for (kind, key), asset in assets.items():
        change = asset["change"]
        if not change or not change["pct"] or abs(change["pct"]) < settings[f"{kind}_pct"]:
            continue
        pct, steam_pct = change["pct"], change["steam_pct"]
        unit_change = abs(asset["price"] - asset["price"] / (1 + exact(pct) / 100))
        if unit_change * asset["amount"] < MIN_MOVE_EUR:
            continue
        if kind == "skin" and shown(unit_change) < MIN_SKIN_CHANGE_EUR:
            continue
        # Si Steam va en sentido contrario, lo probable es que solo haya cambiado la oferta más baja
        if steam_pct is not None and steam_pct * pct < 0:
            continue
        direction = "up" if pct > 0 else "down"
        if (kind, key, direction) in recent:
            continue
        events.append(AlertEvent(
            kind="move",
            asset_type=kind,
            asset_key=key,
            asset_name=asset["name"],
            direction=direction,
            price_eur=asset["price"],
            change_pct=pct,
            since=asset["since"],
        ))
    return sorted(events, key=lambda e: -abs(e.change_pct))


def _number(value: Number, decimals: int) -> str:
    return f"{shown(value, decimals):,}".translate(str.maketrans(",.", ".,"))


def _price(value: Decimal) -> str:
    return f"{_number(value, 2 if value >= 1 else 4 if value >= Decimal('0.01') else 8)} €"


def describe(event: AlertEvent) -> tuple[str, str]:
    """Título y detalle de un aviso para la notificación."""
    if event.kind == "target":
        verb = "ha subido hasta" if event.direction == "up" else "ha bajado hasta"
        return f"{event.asset_name} {verb} {_price(event.price_eur)}", f"Tu alerta: {_price(event.target_eur)}"
    verb = "sube" if event.direction == "up" else "baja"
    period = f"desde el {event.since[8:]}/{event.since[5:7]}" if event.since else "en 24 h"
    return (
        f"{event.asset_name} {verb} un {_number(abs(event.change_pct), 1)} %",
        f"{period[0].upper()}{period[1:]}. Precio: {_price(event.price_eur)}",
    )


def check_alerts() -> None:
    """Guarda los avisos nuevos de cada cartera y los muestra en una sola notificación por cartera."""
    for portfolio_id in portfolio_ids():
        _check_portfolio(portfolio_id)


def _check_portfolio(portfolio_id: int) -> None:
    try:
        with _check_lock:
            with portfolio_session(portfolio_id) as session:
                assets = load_assets(session)
            # Bloqueada desde que se leen las alertas: SQLite reutiliza los ID y se borraría una creada entretanto
            with write_session(portfolio_id) as session:
                settings = load_settings(session)
                events = _reached_targets(session, assets) + _sharp_moves(session, assets, settings)
                now = datetime.utcnow()
                for event in events:  # misma hora: se listan en su orden, primero los más importantes
                    event.created_at = now
                session.add_all(events)
                expired = now - timedelta(days=EVENT_RETENTION_DAYS)
                session.query(AlertEvent).filter(AlertEvent.created_at < expired).delete()
                messages = [describe(e) for e in events]
    except Exception:
        log.exception("[Alertas] Error al comprobar las alertas")
        return
    if messages and settings["windows_enabled"]:
        if len(messages) == 1:
            notify_windows(*messages[0])
        else:
            # Una notificación muestra pocas líneas: el resto se consulta en la app
            shown = [title for title, _ in messages[:3]]
            if len(messages) > 3:
                shown[2:] = [f"y {len(messages) - 2} más"]
            notify_windows(f"{len(messages)} avisos de precio", "\n".join(shown))
