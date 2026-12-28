from fastapi import APIRouter

import respuestas
from casos_de_uso.restaurar import restore_backup
from routers.cartera import CurrentPortfolio
from schemas import Copia

router = APIRouter(prefix="/api/import", tags=["Imports"])


@router.post("/json", response_model=respuestas.BackupRestored)
def restore_backup_json(portfolio: CurrentPortfolio, payload: Copia):
    """Sustituye toda la cartera por el contenido de una copia exportada con GET /api/export/json."""
    restored = restore_backup(portfolio, payload)
    return {
        "message": "Copia restaurada correctamente.",
        "warning": restored.warning,
        "previous_backup": restored.previous_backup,
        "cryptos": restored.cryptos,
        "skins": restored.skins,
        "realized_trades": restored.sales,
        "portfolio_snapshots": restored.snapshots,
    }
