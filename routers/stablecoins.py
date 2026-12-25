from fastapi import APIRouter, HTTPException, status

from database import SessionLocal, StablecoinBalance
from schemas import SaldoEstable

router = APIRouter(prefix="/api/estables", tags=["Stablecoins"])


def _get_or_404(session, balance_id: int) -> StablecoinBalance:
    record = session.get(StablecoinBalance, balance_id)
    if not record:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Ese saldo de moneda estable ya no existe.",
        )
    return record


@router.post("", status_code=status.HTTP_201_CREATED)
def post_stablecoin(payload: SaldoEstable):
    with SessionLocal.begin() as session:
        record = StablecoinBalance(**payload.model_dump())
        session.add(record)
        session.flush()
        return {"message": f"Saldo de {record.symbol} guardado.", "id": record.id}


@router.put("/{balance_id}")
def put_stablecoin(balance_id: int, payload: SaldoEstable):
    with SessionLocal.begin() as session:
        record = _get_or_404(session, balance_id)
        for field, value in payload.model_dump().items():
            setattr(record, field, value)
        return {"message": f"Saldo de {record.symbol} actualizado.", "id": balance_id}


@router.delete("/{balance_id}")
def delete_stablecoin(balance_id: int):
    with SessionLocal.begin() as session:
        record = _get_or_404(session, balance_id)
        symbol = record.symbol
        session.delete(record)
        return {"message": f"Saldo de {symbol} eliminado.", "id": balance_id}
