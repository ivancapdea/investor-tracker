from fastapi import APIRouter, status

import respuestas
from casos_de_uso.estables import add_balance, delete_balance, edit_balance
from routers.cartera import CurrentPortfolio
from schemas import EditarSaldoEstable, SaldoEstable

router = APIRouter(prefix="/api/estables", tags=["Stablecoins"])


@router.post("", status_code=status.HTTP_201_CREATED, response_model=respuestas.CreatedRecord)
def post_stablecoin(portfolio: CurrentPortfolio, payload: SaldoEstable):
    return {"id": add_balance(portfolio, payload), "message": f"Saldo de {payload.symbol} guardado."}


@router.put("/{balance_id}", response_model=respuestas.CreatedRecord)
def put_stablecoin(portfolio: CurrentPortfolio, balance_id: int, payload: EditarSaldoEstable):
    edit_balance(portfolio, balance_id, payload)
    return {"message": f"Saldo de {payload.symbol} actualizado.", "id": balance_id}


@router.delete("/{balance_id}", response_model=respuestas.CreatedRecord)
def delete_stablecoin(portfolio: CurrentPortfolio, balance_id: int, version: str, external: bool = False):
    """external: el saldo ha salido de la cuenta y se apunta como retirada."""
    symbol = delete_balance(portfolio, balance_id, version, external)
    return {"message": f"Saldo de {symbol} eliminado.", "id": balance_id}
