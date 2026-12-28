from fastapi import APIRouter, HTTPException, status

import respuestas
from casos_de_uso.comun import check_version
from database import StablecoinBalance, write_session
from routers.cartera import CurrentPortfolio
from schemas import EditarSaldoEstable, SaldoEstable

router = APIRouter(prefix="/api/estables", tags=["Stablecoins"])


def _get_balance(session, balance_id: int, version: str) -> StablecoinBalance:
    record = session.get(StablecoinBalance, balance_id)
    if not record:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Ese saldo de moneda estable ya no existe.",
        )
    check_version(record, version, "Este saldo")
    return record


@router.post("", status_code=status.HTTP_201_CREATED, response_model=respuestas.CreatedRecord)
def post_stablecoin(portfolio: CurrentPortfolio, payload: SaldoEstable):
    with write_session(portfolio) as session:
        record = StablecoinBalance(**payload.model_dump())
        session.add(record)
        session.flush()
        return {"message": f"Saldo de {record.symbol} guardado.", "id": record.id}


@router.put("/{balance_id}", response_model=respuestas.CreatedRecord)
def put_stablecoin(portfolio: CurrentPortfolio, balance_id: int, payload: EditarSaldoEstable):
    with write_session(portfolio) as session:
        record = _get_balance(session, balance_id, payload.version)
        for field, value in payload.model_dump(exclude={"version"}).items():
            setattr(record, field, value)
        return {"message": f"Saldo de {record.symbol} actualizado.", "id": balance_id}


@router.delete("/{balance_id}", response_model=respuestas.CreatedRecord)
def delete_stablecoin(portfolio: CurrentPortfolio, balance_id: int, version: str):
    with write_session(portfolio) as session:
        record = _get_balance(session, balance_id, version)
        symbol = record.symbol
        session.delete(record)
        return {"message": f"Saldo de {symbol} eliminado.", "id": balance_id}
