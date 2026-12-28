from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Literal, Optional, Union

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator

from dominio.decimales import LARGEST, exact


def _validate_past_date(value: date) -> date:
    # Un día de margen: el navegador puede ir por delante de la hora del servidor
    if value > date.today() + timedelta(days=1):
        raise ValueError("La fecha no puede ser futura.")
    if value < date(2009, 1, 1):
        raise ValueError("La fecha no puede ser anterior a 2009.")
    return value


FechaPasada = Annotated[date, AfterValidator(_validate_past_date)]
# Primero el máximo: exact() redondea a los decimales que se guardan y una cantidad mínima puede quedar en cero
Numero = Annotated[Decimal, Field(ge=-LARGEST, le=LARGEST), AfterValidator(exact)]
Cantidad = Annotated[Numero, Field(gt=0)]
Importe = Annotated[Numero, Field(ge=0)]
FloatSkin = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]


class NuevaInversion(BaseModel):
    """Esquema de entrada para registrar una nueva posición de Crypto o CS2 Skin."""

    tipo: Literal["crypto", "skin"] = Field(..., description="Tipo de activo: 'crypto' o 'skin'")
    # Campos para Crypto
    coin_id: Optional[str] = Field(None, description="Identificador para la API (ej: 'bitcoin', 'ethereum')")
    symbol: Optional[str] = Field(None, description="Ticker de la moneda (ej: 'BTC', 'ETH')")
    buy_currency: Literal["USD", "EUR"] = Field("USD", description="Moneda de buy_price en crypto")
    # Campos para Skin
    market_hash_name: Optional[str] = Field(None, description="Nombre de mercado de Steam del item")
    wear: Optional[str] = Field(None, description="Exterior/desgaste (ej: 'Field-Tested')")
    float_value: Optional[FloatSkin] = Field(None, description="Float del arma (opcional)")
    # Campos comunes
    amount: Cantidad = Field(..., description="Cantidad adquirida")
    buy_price: Importe = Field(..., description="Precio unitario (buy_currency en crypto, EUR en skins)")
    buy_date: Optional[FechaPasada] = Field(None, description="Fecha de compra")
    fee_eur: Importe = Field(Decimal(0), description="Comisión total de la compra en EUR")


# Identifica los datos que mostraba la página: si el registro ha cambiado desde entonces, no se modifica
Version = Annotated[str, Field(description="version del registro en GET /api/inversiones")]


class EditarInversion(BaseModel):
    """
    Esquema de entrada para actualizar una posición existente.
    Un campo opcional ausente se conserva; enviado como null, se borra.
    """

    version: Version
    amount: Cantidad = Field(..., description="Cantidad")
    buy_price: Importe = Field(..., description="Precio unitario de compra (USD para crypto, EUR para skins)")
    symbol: Optional[str] = Field(None, description="Ticker de la moneda (ej: 'BTC', 'ETH')")
    coin_id: Optional[str] = Field(None, description="Identificador CoinGecko (ej: 'bitcoin')")
    market_hash_name: Optional[str] = Field(None, description="Nombre de mercado de Steam del item")
    wear: Optional[str] = Field(None, description="Exterior/desgaste (ej: 'Field-Tested')")
    float_value: Optional[FloatSkin] = Field(None, description="Float del arma (opcional)")
    buy_date: Optional[FechaPasada] = Field(None, description="Fecha de compra")
    fee_eur: Optional[Importe] = Field(None, description="Comisión total de la compra en EUR")


class FechaCompra(BaseModel):
    id: int
    version: Version
    buy_date: FechaPasada


class FechasCompra(BaseModel):
    """Fechas de compra de varias posiciones de cripto a la vez."""

    fechas: list[FechaCompra] = Field(..., min_length=1, max_length=1000)


class SaldoEstable(BaseModel):
    """Esquema de entrada para crear o actualizar el saldo de una moneda estable."""

    model_config = ConfigDict(str_strip_whitespace=True)

    symbol: Literal["USDT", "USDC", "DAI", "FDUSD", "PYUSD", "EURC", "EURI"]
    amount: Cantidad = Field(..., description="Cantidad de monedas")
    location: Optional[str] = Field(None, max_length=40, description="Dónde está guardada (ej: 'KuCoin')")

    @field_validator("location")
    @classmethod
    def _empty_location_is_none(cls, value: Optional[str]) -> Optional[str]:
        return value or None


class EditarSaldoEstable(SaldoEstable):
    version: Version


class NuevaAlerta(BaseModel):
    """Precio objetivo de un activo de la cartera."""

    asset_type: Literal["crypto", "skin"]
    asset_key: str = Field(..., min_length=1, max_length=200, description="Clave del activo en GET /api/alertas")
    target_eur: Cantidad = Field(..., description="Precio unitario en EUR")


Porcentaje = Annotated[float, Field(ge=1, le=1000, allow_inf_nan=False)]


class AjustesAlertas(BaseModel):
    moves_enabled: bool = Field(..., description="Avisar de movimientos bruscos en un día")
    crypto_pct: Porcentaje
    skin_pct: Porcentaje
    windows_enabled: bool = Field(..., description="Mostrar también una notificación de Windows")


class RegistrarVenta(BaseModel):
    """Esquema de entrada para registrar una venta parcial o total."""

    version: Version
    amount_sold: Cantidad = Field(..., description="Cantidad a vender")
    sell_price: Importe = Field(..., description="Precio unitario de venta (USD para crypto, EUR para skins)")
    sold_on: Optional[FechaPasada] = Field(None, description="Fecha de la venta (hoy si se omite)")
    fee_eur: Importe = Field(Decimal(0), description="Comisión de la venta en EUR")


class DeshacerVenta(BaseModel):
    sale_ref: str = Field(..., description="sale_ref de la venta en GET /api/inversiones")


# ------------------------------------------------------------------------------
# Copia de seguridad JSON (GET /api/export/json y POST /api/import/json)
# ------------------------------------------------------------------------------


class _BackupRow(BaseModel):
    model_config = ConfigDict(extra="ignore", allow_inf_nan=False)


class _CryptoPurchase(_BackupRow):
    coin_id: str
    symbol: str
    coingecko_id: Optional[str] = None
    amount: Cantidad
    buy_price: Importe
    paid_price_eur: Optional[Importe] = None
    buy_fx_rate: Optional[Cantidad] = None
    buy_fx_estimated: Optional[bool] = None
    buy_date: Optional[date] = None
    fee_eur: Optional[Numero] = None
    lot_uid: Optional[str] = None


class CryptoBackup(_CryptoPurchase):
    id: int
    last_price_usd: Optional[Numero] = None
    last_price_eur: Optional[Numero] = None
    prices_updated_at: Optional[datetime] = None


class _SkinPurchase(_BackupRow):
    market_hash_name: str
    wear: Optional[str] = None
    float_value: Optional[float] = None
    amount: int = Field(gt=0)
    buy_price: Importe
    buy_date: Optional[date] = None
    fee_eur: Optional[Numero] = None
    lot_uid: Optional[str] = None


class SkinBackup(_SkinPurchase):
    id: int
    last_csfloat_price: Optional[Numero] = None
    last_steam_price: Optional[Numero] = None
    last_skinport_price: Optional[Numero] = None
    external_prices: dict[str, Numero] = {}
    price_dates: dict[str, datetime] = {}  # ausente en copias antiguas
    prices_updated_at: Optional[datetime] = None


class StablecoinBackup(_BackupRow):
    id: int
    symbol: str
    amount: Cantidad
    location: Optional[str] = None


class PriceAlertBackup(_BackupRow):
    asset_type: Literal["crypto", "skin"]
    asset_key: str
    asset_name: str
    direction: Literal["up", "down"]
    target_eur: Cantidad


class CryptoUndo(_CryptoPurchase):
    sale_uid: Optional[str] = None


class SkinUndo(_SkinPurchase):
    sale_uid: Optional[str] = None


class _TradeBackup(_BackupRow):
    id: int
    asset_name: str
    detail: Optional[str] = None
    amount_sold: Numero
    buy_price_eur: Numero
    sell_price_eur: Numero
    pnl_eur: Numero
    pnl_percentage: Numero
    buy_date: Optional[date] = None
    fees_eur: Optional[Numero] = None
    sold_at: Optional[datetime] = None


class CryptoTradeBackup(_TradeBackup):
    asset_type: Literal["crypto"]
    undo: Optional[CryptoUndo] = None  # ausente en copias antiguas


class SkinTradeBackup(_TradeBackup):
    asset_type: Literal["skin"]
    undo: Optional[SkinUndo] = None


TradeBackup = Annotated[Union[CryptoTradeBackup, SkinTradeBackup], Field(discriminator="asset_type")]


class SnapshotBackup(_BackupRow):
    id: int
    date: date
    total_value_eur: Numero
    min_value_eur: Optional[Numero] = None
    max_value_eur: Optional[Numero] = None
    total_invested_eur: Numero
    crypto_value_eur: Numero
    skins_value_eur: Numero
    realized_pnl_eur: Numero = Decimal(0)
    created_at: Optional[datetime] = None


class PriceHistoryBackup(_BackupRow):
    asset_type: Literal["crypto", "skin"]
    asset_key: str
    day: date
    price_eur: Cantidad
    price_usd: Optional[Numero] = None
    steam_price_eur: Optional[Numero] = None
    source: str


class CopiaSeguridad(_BackupRow):
    usd_eur_rate: Optional[Cantidad] = None
    crypto_investments: list[CryptoBackup]
    skin_investments: list[SkinBackup]
    realized_trades: list[TradeBackup]
    portfolio_snapshots: list[SnapshotBackup]
    # Ausentes en copias antiguas. Las monedas estables son patrimonio y se sustituyen siempre;
    # el histórico de precios y las alertas actuales se conservan
    stablecoin_balances: Optional[list[StablecoinBackup]] = None
    price_history: Optional[list[PriceHistoryBackup]] = None
    price_alerts: Optional[list[PriceAlertBackup]] = None
