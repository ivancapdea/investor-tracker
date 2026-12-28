from fastapi import APIRouter

from casos_de_uso.restaurar import restore_backup
from schemas import CopiaSeguridad

router = APIRouter(prefix="/api/import", tags=["Imports"])


@router.post("/json")
def restore_backup_json(payload: CopiaSeguridad):
    """Sustituye toda la cartera por el contenido de una copia exportada con GET /api/export/json."""
    restored = restore_backup(payload)
    return {
        "message": "Copia restaurada correctamente.",
        "warning": restored.warning,
        "previous_backup": restored.previous_backup,
        "cryptos": len(payload.crypto_investments),
        "skins": len(payload.skin_investments),
        "realized_trades": len(payload.realized_trades),
        "portfolio_snapshots": len(payload.portfolio_snapshots),
    }
