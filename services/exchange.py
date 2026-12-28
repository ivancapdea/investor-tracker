"""
Cambio USD -> EUR. Leerlo no consulta la red ni escribe en la base; de actualizarlo se encarga refresh_rate, con su
propia sesión.
"""
import threading
import time
from bisect import bisect_right
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Iterable, NamedTuple, Optional

import proveedores
from database import AppSetting, SessionLocal, write_session
from dominio.decimales import exact
from registro import log

EMERGENCY_RATE = Decimal("0.92")  # sin conexión y sin ninguno guardado
MAX_AGE = timedelta(hours=12)
RETRY_SECONDS = 300  # espera tras un fallo de las fuentes

_KEY = "usd_eur_rate"
_lock = threading.Lock()
_retry_at = 0.0
_history: dict[str, float] = {}


class Rate(NamedTuple):
    value: Decimal
    updated_at: Optional[datetime]
    is_emergency: bool = False  # no se conoce ninguno: es un valor fijo, solo aproximado

    @property
    def is_recent(self) -> bool:
        """False si no sirve como el cambio de hoy."""
        return self.updated_at is not None and datetime.utcnow() - self.updated_at < timedelta(days=1)

    @property
    def is_stale(self) -> bool:
        return self.updated_at is None or datetime.utcnow() - self.updated_at >= MAX_AGE


def load_rate(session) -> Rate:
    """El último conocido. Quien lo use debe avisar si is_emergency."""
    # Por columnas: la sesión no se queda con un valor que otra pueda cambiar
    row = session.query(AppSetting.value, AppSetting.updated_at).filter(AppSetting.key == _KEY).first()
    try:
        if row and exact(row.value) > 0:
            return Rate(exact(row.value), row.updated_at)
    except InvalidOperation:
        pass  # guardado con un valor que no es un número
    return Rate(EMERGENCY_RATE, None, is_emergency=True)


def usd_to_eur(session) -> Decimal:
    return load_rate(session).value


def refresh_rate(force: bool = False) -> None:
    """
    Consulta el cambio si falta o ha caducado. force no espera tras un fallo. Puede tardar unos segundos: nunca dentro
    de write_session, que bloquearía su propia escritura.
    """
    global _retry_at
    with _lock:
        try:
            with SessionLocal() as session:
                rate = load_rate(session)
            if not rate.is_stale or (time.monotonic() < _retry_at and not force):
                return
            latest = proveedores.current.frankfurter.latest() or proveedores.current.open_er.latest()
            if latest is None:
                _retry_at = time.monotonic() + RETRY_SECONDS
                using = f"{EMERGENCY_RATE}, aproximado" if rate.is_emergency else "el último conocido"
                log.warning("[Cambio] Ninguna fuente da el cambio USD/EUR: se usa %s.", using)
                return
            with write_session(None) as session:
                session.merge(AppSetting(key=_KEY, value=str(latest.amount), updated_at=latest.at))
            log.info("[Cambio] Cambio USD/EUR actualizado (%s).", latest.source)
        except Exception:
            log.exception("[Cambio] Error al actualizar el cambio USD/EUR")


def rates_on(days: Iterable[str]) -> dict[str, float]:
    """
    El de cada día ('YYYY-MM-DD'), o del último día hábil anterior, con una sola consulta para todos.
    Omite los días que no se puedan consultar.
    """
    wanted = set(days)
    pending = sorted(wanted - _history.keys())
    found: dict[str, float] = {}
    if pending:
        # Margen para que un primer día festivo tenga un día hábil anterior
        start = date.fromisoformat(pending[0]) - timedelta(days=10)
        series = proveedores.current.frankfurter.daily(f"{start}..{pending[-1]}")
        quoted = sorted(series)
        for day in pending:
            position = bisect_right(quoted, day)
            if position:
                found[day] = series[quoted[position - 1]]
        # El cambio de los últimos días aún puede variar: solo se memoriza el histórico
        settled = (date.today() - timedelta(days=1)).isoformat()
        _history.update({day: rate for day, rate in found.items() if day < settled})
    return {day: _history[day] for day in wanted if day in _history} | found
