"""
Lo que devuelve cada ruta de la API; lo que recibe está en schemas.py. De los dos salen los tipos de la página:
después de cambiarlos hay que ejecutar generar_tipos.py.
"""

from decimal import Decimal
from typing import Annotated, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer

from schemas import StablecoinSymbol

# En JSON, un número: Pydantic mandaría un Decimal como texto
Number = Annotated[Decimal, PlainSerializer(float, return_type=float, when_used="json")]

type AssetType = Literal["crypto", "skin"]
type ChangePeriod = Literal["1d", "7d", "30d"]
type SkinPriceSource = Literal["csfloat", "steam", "external", "none"]
type PriceHistorySource = Literal["binance", "kucoin", "coingecko", "csfloat", "app"]
type NewsCategory = Literal["cripto", "economia", "bolsa", "cs2"]


class Response(BaseModel):
    """Un dato que no esté declarado es un error y no se pierde en silencio."""

    model_config = ConfigDict(extra="forbid")


# ------------------------------------------------------------------------------
# Resultado de una operación
# ------------------------------------------------------------------------------


class Message(Response):
    message: str


class CreatedRecord(Message):
    id: int


class PurchaseChanged(Message):
    id: str
    tipo: AssetType


class PurchaseSaved(PurchaseChanged):
    warning: Optional[str] = Field(description="Algo que revisar, aunque se haya guardado. Ya está dentro de message")


class BuyDatesSaved(Message):
    warning: Optional[str]
    cost_change_eur: Number = Field(description="Variación del coste total al usar el cambio de cada día")


class SaleSaved(Message):
    warning: Optional[str]
    trade_id: str
    pnl_eur: Number
    pnl_percentage: Number
    remaining_amount: Number


class SaleDeleted(Response):
    status: Literal["deleted"]
    id: str


class BackupRestored(Message):
    warning: Optional[str]
    previous_backup: Optional[str] = Field(description="Archivo con lo que había antes")
    cryptos: int
    skins: int
    realized_trades: int
    portfolio_snapshots: int


class SalesChange(Response):
    """Rechazo (409): la corrección cambia el beneficio de ventas ya registradas y hay que confirmarla."""

    detail: str
    code: Literal["confirm_sales_change"]
    sales: int
    pnl_before_eur: Number
    pnl_after_eur: Number


class Health(Response):
    status: Literal["ok"]


# ------------------------------------------------------------------------------
# Cartera
# ------------------------------------------------------------------------------


class PriceChange(Response):
    """Variación del precio de mercado en un período, en %."""

    pct: float
    steam_pct: Optional[float] = Field(description="La de Steam, para contrastar la de otro mercado de skins")


class _Purchase(Response):
    """Lo común a una compra de cualquier tipo."""

    id: str
    version: str = Field(description="Se devuelve al modificarla: si ya no es la actual, el servidor lo rechaza (409)")
    asset_key: str = Field(description="Identifica el activo: es la misma en todas sus compras")
    asset_name: str
    buy_price_eur: Number = Field(description="Precio unitario, sin comisiones")
    buy_date: Optional[str]
    fee_eur: Number
    prices_updated_at: Optional[str]
    price_stale: bool = Field(description="El precio es antiguo porque no se ha podido actualizar")
    previous_price_eur: Optional[Number] = Field(
        description="Precio con el que se compara hoy, o el de compra si es posterior; null si no se conoce"
    )
    price_changes: dict[ChangePeriod, PriceChange]
    total_invested_eur: Number = Field(description="Coste, con comisiones")
    total_value_eur: Number
    pnl_eur: Number
    pnl_percentage: Number


class CryptoInvestment(_Purchase):
    coin_id: str
    coingecko_id: Optional[str]
    symbol: str
    amount: Number
    buy_price: Number = Field(description="Precio unitario en USD")
    paid_price_eur: Optional[Number] = Field(description="Precio unitario si se registró en euros; null si fue en dólares")
    buy_fx_rate: Optional[Number]
    buy_fx_estimated: bool = Field(description="El cambio USD/EUR de la compra no corresponde a una fecha conocida")
    current_price_usd: Number
    current_price_eur: Number


class SkinInvestment(_Purchase):
    market_hash_name: str
    wear: Optional[str]
    float_value: Optional[float]
    amount: int
    precio_csfloat: Optional[Number]
    precio_steam: Optional[Number]
    precio_skinport: Optional[Number]
    external_prices: dict[str, Number]
    price_steam_eur: Number
    price_real_eur: Number = Field(description="El que valora la skin; 0 si ningún mercado lo da")
    price_source: SkinPriceSource


class StablecoinBalance(Response):
    id: int
    version: str
    symbol: StablecoinSymbol
    amount: Number
    location: Optional[str] = Field(description="Exchange o monedero donde está")
    price_eur: Number
    value_eur: Number


class RealizedTrade(Response):
    id: str
    asset_type: AssetType
    asset_name: str
    detail: Optional[str]
    amount_sold: Number
    buy_price_eur: Number
    sell_price_eur: Number
    pnl_eur: Number
    pnl_percentage: Number
    buy_date: Optional[str]
    fees_eur: Number
    sold_at: Optional[str]


class TrashedPurchase(Response):
    """Compra eliminada que todavía se puede restaurar."""

    id: str
    asset_type: AssetType
    asset_name: str
    amount: Number
    buy_price_eur: Number
    buy_date: Optional[str]
    deleted_at: str
    purge_at: str = Field(description="Cuándo se eliminará sola definitivamente")


class PortfolioResponse(Response):
    api_version: int
    refreshing: bool = Field(description="El servidor está consultando cotizaciones en segundo plano")
    cryptos: list[CryptoInvestment]
    skins: list[SkinInvestment]
    stablecoins: list[StablecoinBalance]
    realized_trades: list[RealizedTrade]
    trash: list[TrashedPurchase]
    usd_eur_rate: Number
    usd_eur_rate_estimated: bool = Field(description="No se conoce ningún cambio real y se usa uno fijo")
    previous_day: Optional[str] = Field(description="Día (UTC) con el que se comparan hoy las skins; null sin histórico")
    history_since: Optional[str] = Field(description="Primer día (UTC) con precios de skins guardados")
    last_backup_at: Optional[str]


class SummaryGroup(Response):
    total_value_eur: Number
    total_invested_eur: Number
    pnl_eur: Number
    pnl_percentage: Number
    allocation_percentage: Number


class SummaryBreakdown(Response):
    crypto: SummaryGroup
    skins: SummaryGroup


class SummaryResponse(Response):
    total_value_eur: Number
    total_invested_eur: Number
    total_pnl_eur: Number
    total_pnl_percentage: Number
    total_realized_pnl_eur: Number
    usd_eur_rate: Number
    breakdown: SummaryBreakdown


class PortfolioSnapshot(Response):
    """Valor bruto de la cartera al final de un día."""

    id: int
    date: str
    total_value_eur: Number
    min_value_eur: Number
    max_value_eur: Number
    total_invested_eur: Number
    crypto_value_eur: Number
    skins_value_eur: Number
    realized_pnl_eur: Number


class PriceHistoryResponse(Response):
    points: list[tuple[str, float]] = Field(description="Precio en euros de cada día (UTC), del más antiguo al más reciente")
    sources: list[PriceHistorySource] = Field(description="'app' son los guardados por la aplicación")


# ------------------------------------------------------------------------------
# Alertas
# ------------------------------------------------------------------------------


class AlertSettings(Response):
    moves_enabled: bool
    crypto_pct: float
    skin_pct: float
    windows_enabled: bool


class AlertAsset(Response):
    """Activo de la cartera para el que se puede crear una alerta."""

    asset_type: AssetType
    asset_key: str
    asset_name: str
    price_eur: Number


class PriceAlert(Response):
    """Alerta activa. Desaparece al saltar y queda como aviso."""

    id: int
    asset_type: AssetType
    asset_key: str
    asset_name: str
    direction: Literal["up", "down"]
    target_eur: Number
    price_eur: Optional[Number] = Field(description="null si el activo ya no está en la cartera")


class AlertEvent(Response):
    id: int
    kind: Literal["target", "move"] = Field(description="'target': llegó al precio de una alerta; 'move': movimiento brusco")
    asset_type: AssetType
    asset_key: str
    asset_name: str
    direction: Literal["up", "down"]
    price_eur: Number
    target_eur: Optional[Number]
    change_pct: Optional[float]
    since: Optional[str] = Field(description="Día con el que se compara el movimiento; null = hace 24 h")
    is_read: bool
    created_at: str


class AlertsResponse(Response):
    settings: AlertSettings
    unread: int
    events: list[AlertEvent]
    alerts: list[PriceAlert]
    assets: list[AlertAsset]


# ------------------------------------------------------------------------------
# Noticias
# ------------------------------------------------------------------------------


class NewsItem(Response):
    id: str
    source: str
    category: NewsCategory
    title: str
    url: str
    lang: str
    published_at: str


class FeaturedNews(Response):
    """Noticia que puede afectar a la cartera; el resto de sus datos están en items."""

    item_id: str
    level: Literal["destacada", "secundaria"]
    score: float
    event: str
    reasons: list[str]


class NewsSource(Response):
    id: str
    name: str
    category: NewsCategory
    official: bool
    status: Literal["pending", "down", "empty", "ok", "quiet"] = Field(
        description="quiet: responde, pero sin noticias recientes; empty: responde sin ninguna noticia"
    )
    count: int
    last_success_at: Optional[str]
    retry_at: Optional[str] = Field(description="Hasta entonces no admite otra descarga; null si ya la admite")


class NewsResponse(Response):
    refreshing: bool = Field(description="El servidor está descargando noticias en segundo plano")
    updated_at: Optional[str]
    featured: list[FeaturedNews]
    items: list[NewsItem]
    sources: list[NewsSource]
