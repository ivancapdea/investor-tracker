"""
Configuración: se lee y se comprueba aquí, y en ningún otro sitio. Sale de .env y de las variables de entorno.

Un valor mal escrito impide arrancar y el mensaje dice cuál es: ignorarlo dejaría creer que se está aplicando.
"""
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

load_dotenv()

DEFAULT_DB_PATH = Path(__file__).resolve().parent / "inversiones.db"
# Lo que se puede poner en DISABLED_SOURCES
PRICE_SOURCES = (
    "coingecko", "binance", "kucoin", "csfloat", "steam", "skinport", "waxpeer", "steamwebapi", "frankfurter", "open_er",
)
NEWS_SOURCES = (
    "criptonoticias", "bit2me", "investing_cripto", "europapress", "dw_economia", "investing_economia", "bce", "fed",
    "cincodias", "steam_cs2", "gametracking_cs2",
)


class ConfigError(ValueError):
    """Un valor de .env no es válido. El mensaje nunca incluye una clave."""


@dataclass(frozen=True)
class Settings:
    db_path: Path
    backup_copy_dir: Optional[Path]  # fuera de este disco; None = no se copia
    disabled_sources: frozenset[str]
    access_token: str = field(repr=False)
    csfloat_api_key: str = field(repr=False)
    steamwebapi_key: str = field(repr=False)


def _text(name: str) -> str:
    return os.getenv(name, "").strip()


def _api_key(name: str) -> str:
    """Va en una cabecera o en una dirección, que no admiten cualquier carácter."""
    key = _text(name)
    if not key.isascii() or any(c.isspace() for c in key):
        raise ConfigError(f"{name} contiene espacios o caracteres no válidos. Cópiala de nuevo en .env.")
    return key


def _disabled_sources() -> frozenset[str]:
    names = {name.strip().lower() for name in _text("DISABLED_SOURCES").split(",")} - {""}
    known = PRICE_SOURCES + NEWS_SOURCES
    unknown = sorted(names - set(known))
    if unknown:
        raise ConfigError(f"DISABLED_SOURCES: no existe {', '.join(unknown)}. Las fuentes son: {', '.join(known)}.")
    return frozenset(names)


def _db_path() -> Path:
    """Ruta absoluta: la base usada no depende de la carpeta desde la que se arranque la aplicación."""
    path = Path(_text("INVESTOR_DB_PATH") or DEFAULT_DB_PATH).absolute()
    if not path.parent.is_dir():
        raise ConfigError(f"INVESTOR_DB_PATH: no existe la carpeta {path.parent}.")
    if path.is_dir():
        raise ConfigError(f"INVESTOR_DB_PATH: {path} es una carpeta. Falta el nombre del archivo.")
    return path


def _backup_copy_dir(db_path: Path) -> Optional[Path]:
    """Que no exista no es un error: un disco externo puede no estar conectado al arrancar."""
    if not _text("BACKUP_COPY_DIR"):
        return None
    folder = Path(_text("BACKUP_COPY_DIR"))
    if not folder.is_absolute():
        raise ConfigError("BACKUP_COPY_DIR: escribe la ruta completa, con la unidad. Ejemplo: E:/Copias")
    # Sin resolve(): preguntaría al disco, y uno de red desconectado tarda en responder
    if Path(os.path.normpath(folder)).is_relative_to(os.path.normpath(db_path.parent / "backups")):
        raise ConfigError("BACKUP_COPY_DIR: las copias ya se guardan en esa carpeta. Elige una en otro disco.")
    return folder


def read_settings() -> Settings:
    db_path = _db_path()
    return Settings(
        db_path=db_path,
        backup_copy_dir=_backup_copy_dir(db_path),
        disabled_sources=_disabled_sources(),
        access_token=_text("APP_ACCESS_TOKEN"),
        csfloat_api_key=_api_key("CSFLOAT_API_KEY"),
        steamwebapi_key=_api_key("STEAMWEBAPI_KEY"),
    )
