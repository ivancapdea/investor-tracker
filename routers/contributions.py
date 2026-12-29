from fastapi import APIRouter, status

import respuestas
from casos_de_uso.aportaciones import add_flow, delete_flow, edit_flow
from database import portfolio_session
from routers.cartera import CurrentPortfolio
from schemas import Aportacion, EditarAportacion
from services.contributions import build_flows, moved_by_trades
from services.exchange import usd_to_eur
from services.ledger import load_flows, load_lots

router = APIRouter(prefix="/api/aportaciones", tags=["Contributions"])

_NAMES = {"deposit": "Aportación", "withdrawal": "Retirada"}


@router.get("", response_model=respuestas.ContributionsResponse)
def get_contributions(portfolio: CurrentPortfolio):
    with portfolio_session(portfolio) as session:
        fx_rate = usd_to_eur(session)
        bought, sold = moved_by_trades(load_lots(session), fx_rate)
        return {"flows": build_flows(load_flows(session), fx_rate), "from_purchases_eur": bought, "from_sales_eur": sold}


@router.post("", status_code=status.HTTP_201_CREATED, response_model=respuestas.FlowSaved)
def post_contribution(portfolio: CurrentPortfolio, payload: Aportacion):
    saved = add_flow(portfolio, payload)
    return _saved(f"{_NAMES[payload.kind]} guardada.", saved.id, saved.warning)


@router.put("/{flow_id}", response_model=respuestas.FlowSaved)
def put_contribution(portfolio: CurrentPortfolio, flow_id: str, payload: EditarAportacion):
    return _saved(f"{_NAMES[payload.kind]} actualizada.", flow_id, edit_flow(portfolio, flow_id, payload))


@router.delete("/{flow_id}", response_model=respuestas.FlowChanged)
def delete_contribution(portfolio: CurrentPortfolio, flow_id: str, version: str):
    """La manda a la papelera."""
    delete_flow(portfolio, flow_id, version)
    return {"message": "Movimiento enviado a la papelera.", "id": flow_id}


def _saved(message: str, flow_id: str, warning: str | None) -> dict:
    return {"message": f"{message} {warning}" if warning else message, "id": flow_id, "warning": warning}
