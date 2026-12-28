from fastapi import APIRouter, HTTPException, status

import respuestas
from database import AlertEvent, PriceAlert, portfolio_session, write_session
from routers.cartera import CurrentPortfolio
from schemas import AjustesAlertas, NuevaAlerta
from services.alerts import load_assets, load_settings, save_settings
from services.notifications import notify_windows
from services.portfolio_service import iso_utc

router = APIRouter(prefix="/api/alertas", tags=["Alerts"])

MAX_EVENTS = 50


@router.get("", response_model=respuestas.AlertsResponse)
def get_alerts(portfolio: CurrentPortfolio):
    with portfolio_session(portfolio) as session:
        assets = load_assets(session)
        events = session.query(AlertEvent).order_by(AlertEvent.created_at.desc(), AlertEvent.id)
        return {
            "settings": load_settings(session),
            "unread": events.filter(AlertEvent.is_read.is_(False)).count(),
            "events": [
                {
                    "id": e.id,
                    "kind": e.kind,
                    "asset_type": e.asset_type,
                    "asset_key": e.asset_key,
                    "asset_name": e.asset_name,
                    "direction": e.direction,
                    "price_eur": e.price_eur,
                    "target_eur": e.target_eur,
                    "change_pct": e.change_pct,
                    "since": e.since,
                    "is_read": e.is_read,
                    "created_at": iso_utc(e.created_at),
                }
                for e in events.limit(MAX_EVENTS)
            ],
            "alerts": [
                {
                    "id": a.id,
                    "asset_type": a.asset_type,
                    "asset_key": a.asset_key,
                    "asset_name": a.asset_name,
                    "direction": a.direction,
                    "target_eur": a.target_eur,
                    # None si el activo ya no está en la cartera: no se consulta su precio
                    "price_eur": assets.get((a.asset_type, a.asset_key), {}).get("price"),
                }
                # En Python: en la base el precio es texto y 100 iría antes que 9
                for a in sorted(session.query(PriceAlert), key=lambda a: (a.asset_name, a.target_eur))
            ],
            # Activos para los que se puede crear una alerta
            "assets": sorted(
                (
                    {"asset_type": kind, "asset_key": key, "asset_name": a["name"], "price_eur": a["price"]}
                    for (kind, key), a in assets.items()
                ),
                key=lambda a: (a["asset_type"], a["asset_name"].lower()),
            ),
        }


@router.post("", status_code=status.HTTP_201_CREATED, response_model=respuestas.CreatedRecord)
def post_alert(portfolio: CurrentPortfolio, payload: NuevaAlerta):
    """Avisará al subir o al bajar hasta el precio, según dónde esté ahora la cotización."""
    with portfolio_session(portfolio) as session:
        asset = load_assets(session).get((payload.asset_type, payload.asset_key))
    if not asset:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Ese activo no está en tu cartera o aún no tiene cotización.",
        )
    if payload.target_eur == asset["price"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Ese es el precio actual. Indica uno más alto o más bajo.",
        )
    with write_session(portfolio) as session:
        same = session.query(PriceAlert).filter_by(**payload.model_dump())
        if same.first():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="Ya tienes una alerta igual."
            )
        alert = PriceAlert(
            **payload.model_dump(),
            asset_name=asset["name"],
            direction="up" if payload.target_eur > asset["price"] else "down",
        )
        session.add(alert)
        session.flush()
        return {"message": f"Alerta de {alert.asset_name} creada.", "id": alert.id}


@router.put("/ajustes", response_model=respuestas.Message)
def put_settings(portfolio: CurrentPortfolio, payload: AjustesAlertas):
    with write_session(portfolio) as session:
        save_settings(session, payload.model_dump())
    return {"message": "Ajustes guardados."}


@router.post("/leidos", response_model=respuestas.Message)
def mark_events_read(portfolio: CurrentPortfolio):
    with write_session(portfolio) as session:
        session.query(AlertEvent).filter(AlertEvent.is_read.is_(False)).update({"is_read": True})
    return {"message": "Avisos leídos."}


@router.post("/prueba", response_model=respuestas.Message)
def test_notification():
    if not notify_windows("Las alertas funcionan", "Así te avisará Investment Tracker."):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Windows no ha mostrado la notificación. Revisa Configuración > Sistema > Notificaciones.",
        )
    return {"message": "Notificación enviada."}


@router.delete("/{alert_id}", response_model=respuestas.CreatedRecord)
def delete_alert(portfolio: CurrentPortfolio, alert_id: int):
    with write_session(portfolio) as session:
        alert = session.get(PriceAlert, alert_id)
        if not alert:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Esa alerta ya no existe o ya ha saltado."
            )
        session.delete(alert)
    return {"message": "Alerta eliminada.", "id": alert_id}
