from fastapi import APIRouter, status

import respuestas
from casos_de_uso.traspasos import move, undo_move
from database import portfolio_session
from routers.cartera import CurrentPortfolio
from schemas import NuevoTraspaso
from services.exchange import usd_to_eur
from services.ledger import load_transfers
from services.places import build_transfers

router = APIRouter(prefix="/api/traspasos", tags=["Transfers"])


@router.get("", response_model=respuestas.TransfersResponse)
def get_transfers(portfolio: CurrentPortfolio):
    with portfolio_session(portfolio) as session:
        return {"transfers": build_transfers(session, load_transfers(session), usd_to_eur(session))}


@router.post("", status_code=status.HTTP_201_CREATED, response_model=respuestas.TransferChanged)
def post_transfer(portfolio: CurrentPortfolio, payload: NuevoTraspaso):
    """Sin origin, solo indica dónde está lo que no se sabía."""
    return {"id": move(portfolio, payload), "message": "Traspaso guardado." if payload.origin else "Lugar guardado."}


@router.post("/{transfer_id}/deshacer", response_model=respuestas.TransferChanged)
def undo_transfer(portfolio: CurrentPortfolio, transfer_id: str):
    undone = undo_move(portfolio, transfer_id)
    return {"id": undone.id, "message": f"Traspaso de {undone.data.symbol} deshecho."}
