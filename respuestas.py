"""
Lo que devuelve cada ruta de la API; lo que recibe está en schemas.py. De los dos salen los tipos de la página:
después de cambiarlos hay que ejecutar generar_tipos.py.
"""

from decimal import Decimal
from typing import Annotated, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer

from schemas import Counterparty, StablecoinSymbol

# En JSON, un número: Pydantic mandaría un Decimal como texto
Number = Annotated[Decimal, PlainSerializer(float, return_type=float, when_used="json")]

type AssetType = Literal["crypto", "skin"]
# Lo que puede haber en la papelera: también una aportación o una retirada
type EntryType = Literal["crypto", "skin", "cash"]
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


class TrashChanged(Message):
    id: str
    tipo: EntryType


class FlowChanged(Message):
    id: str


class TransferChanged(Message):
    id: str


class FlowSaved(FlowChanged):
    warning: Optional[str] = Field(description="Algo que revisar, aunque se haya guardado. Ya está dentro de message")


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


class Result(Response):
    """Lo que vale algo y lo que se gana con ello."""

    value_eur: Number = Field(description="Sin cotización, el coste")
    pnl_eur: Number
    pnl_percentage: Number


class Figures(Result):
    price_eur: Number = Field(description="Precio unitario; 0 sin cotización")


class CryptoFigures(Figures):
    price_usd: Number


class _Purchase(Response):
    """Lo común a una compra de cualquier tipo."""

    id: str
    version: str = Field(description="Se devuelve al modificarla: si ya no es la actual, el servidor lo rechaza (409)")
    asset_key: str = Field(description="Identifica el activo: es la misma en todas sus compras")
    asset_name: str
    buy_price_eur: Number = Field(description="Precio unitario, sin comisiones")
    buy_date: Optional[str]
    fee_eur: Number
    added_cost_eur: Number = Field(description="Lo que cuestan además del precio: fee_eur y las unidades perdidas en traspasos")
    prices_updated_at: Optional[str]
    price_stale: bool = Field(description="El precio es antiguo porque no se ha podido actualizar")
    previous_price_eur: Optional[Number] = Field(
        description="Precio con el que se compara hoy, o el de compra si es posterior; null si no se conoce"
    )
    price_changes: dict[ChangePeriod, PriceChange]
    total_invested_eur: Number = Field(description="Coste, con comisiones")


class CryptoInvestment(_Purchase):
    coin_id: str
    coingecko_id: Optional[str]
    symbol: str
    amount: Number
    buy_price: Number = Field(description="Precio unitario en USD")
    paid_price_eur: Optional[Number] = Field(description="Precio unitario si se registró en euros; null si fue en dólares")
    buy_fx_rate: Optional[Number]
    buy_fx_estimated: bool = Field(description="El cambio USD/EUR de la compra no corresponde a una fecha conocida")
    new_money: bool = Field(description="Se pagó con dinero nuevo: cuenta como aportación")
    gross: CryptoFigures
    net: CryptoFigures


class SkinInvestment(_Purchase):
    market_hash_name: str
    wear: Optional[str]
    float_value: Optional[float]
    amount: int
    precio_csfloat: Optional[Number]
    precio_steam: Optional[Number]
    precio_skinport: Optional[Number]
    external_prices: dict[str, Number]
    price_source: SkinPriceSource = Field(description="De dónde sale el precio que la valora")
    gross: Figures
    net: Figures


class StablecoinBalance(Response):
    id: int
    version: str
    symbol: StablecoinSymbol
    amount: Number
    location: Optional[str] = Field(description="Exchange o monedero donde está")
    price_eur: Number
    value_eur: Number


class PlaceValue(Response):
    value_eur: Number


class PlacedCoin(Response):
    """La parte de una criptomoneda que hay en un lugar."""

    asset_key: str
    asset_name: str
    amount: Number
    total_invested_eur: Number
    gross: Result
    net: Result


class PlacedStablecoin(Response):
    symbol: StablecoinSymbol
    amount: Number
    value_eur: Number


class Place(Response):
    """Exchange o monedero y lo que hay en él."""

    name: Optional[str] = Field(description="null: lo que no se ha indicado dónde está")
    coins: list[PlacedCoin]
    stablecoins: list[PlacedStablecoin]
    gross: PlaceValue = Field(description="Con las monedas estables")
    net: PlaceValue


class Transfer(Response):
    id: str
    asset_type: Literal["crypto", "cash"]
    symbol: str
    day: str
    sent: Number
    received: Number
    fee: Number = Field(description="Lo que no llegó")
    fee_eur: Optional[Number] = Field(description="Al precio actual; null sin cotización")
    origin: Optional[str] = Field(description="null: no se sabía dónde estaba")
    destination: str


class TransfersResponse(Response):
    transfers: list[Transfer]


class RealizedTrade(Response):
    id: str
    asset_type: AssetType
    asset_name: str
    detail: Optional[str]
    amount_sold: Number
    buy_price_eur: Number
    sell_price_eur: Number
    received_eur: Number = Field(description="Precio por unidades, sin descontar comisiones")
    pnl_eur: Number
    pnl_percentage: Number
    buy_date: Optional[str]
    fees_eur: Number
    sold_at: Optional[str]


class TrashedPurchase(Response):
    """Compra, aportación o retirada eliminada que todavía se puede restaurar."""

    id: str
    asset_type: EntryType
    asset_name: str
    amount: Number
    buy_price_eur: Number
    buy_date: Optional[str]
    deleted_at: str
    purge_at: str = Field(description="Cuándo se eliminará sola definitivamente")


class AssetFigures(Figures):
    price_usd: Optional[Number] = Field(None, description="Solo en criptomonedas")
    break_even_percentage: Optional[Number] = Field(
        description="Cuánto tiene que variar el precio para recuperar el coste; null sin cotización"
    )


class Asset(Response):
    """Un activo con todas sus compras."""

    asset_type: AssetType
    asset_key: str
    asset_name: str
    amount: Number
    buy_price_eur: Number = Field(description="Precio medio de compra, sin comisiones")
    buy_price_usd: Optional[Number] = Field(description="El mismo en USD; null en skins")
    average_cost_eur: Number = Field(description="Coste medio de una unidad, con comisiones")
    total_invested_eur: Number
    gross: AssetFigures
    net: AssetFigures


class Totals(Response):
    total_value_eur: Number
    total_invested_eur: Number
    pnl_eur: Number
    pnl_percentage: Number


class SummaryGroup(Totals):
    allocation_percentage: Number = Field(description="Parte del valor de la cartera")


class DayChange(Response):
    """Cuánto ha cambiado el valor de las compras actuales: en 24 h las criptomonedas y desde previous_day las skins."""

    eur: Number
    pct: Number
    cryptos: int = Field(description="Compras de criptomonedas incluidas")
    skins: int = Field(description="Compras de skins incluidas")
    missing: int = Field(description="Compras sin precio con el que comparar, no incluidas")


class AllocationSlice(Response):
    name: Optional[str] = Field(description="null: los activos menores, juntos")
    value_eur: Number
    percentage: Number


class Overview(Response):
    total: Totals
    crypto: SummaryGroup = Field(description="Con las monedas estables")
    skins: SummaryGroup
    coins: Totals = Field(description="Criptomonedas sin las monedas estables")
    steam_value_eur: Number = Field(description="Valor de las skins a precio de Steam")
    day_change: Optional[DayChange] = Field(description="null si no hay con qué comparar")
    allocation: list[AllocationSlice]


class Summary(Response):
    gross: Overview
    net: Overview
    realized_pnl_eur: Number
    stablecoins_eur: Number


class MoverFigures(Response):
    price_eur: Number
    change_eur: Number = Field(description="Lo que ha cambiado en el período el valor de las unidades actuales")
    pnl_eur: Number
    pnl_percentage: Number


class PriceMover(Response):
    asset_key: str
    asset_name: str
    pct: float
    opposing_steam_pct: Optional[float] = Field(
        description="Variación en Steam cuando va en sentido contrario: puede que solo haya cambiado la oferta más baja"
    )
    gross: MoverFigures
    net: MoverFigures


class PriceMovers(Response):
    up: list[PriceMover]
    down: list[PriceMover]
    has_data: bool = Field(description="false: aún no hay histórico del período; true sin movimientos: no ha cambiado nada")


class PeriodMovers(Response):
    crypto: PriceMovers
    skins: PriceMovers


class RealReturn(Response):
    """Resultado del dinero puesto: lo que vale más lo que salió, menos lo que entró."""

    contributed_eur: Number
    withdrawn_eur: Number
    net_contributed_eur: Number
    unknown_in_eur: Number = Field(description="Parte de lo aportado sin origen conocido")
    unknown_out_eur: Number = Field(description="Parte de lo retirado sin destino conocido")
    value_eur: Number
    result_eur: Number
    result_percentage: Number = Field(description="Sobre todo lo aportado")
    worst_case_eur: Number = Field(description="Si lo que salió sin destino conocido se hubiera perdido")
    unreconciled_eur: Number = Field(description="Parte del resultado que no explican las compras y ventas registradas")
    annual_pct: Optional[float] = Field(description="Rentabilidad anual (XIRR), en %")
    annual_missing: Optional[Literal["undated", "short", "undefined"]] = Field(
        description="Por qué no hay rentabilidad anual: falta alguna fecha, no ha pasado un año o no tiene una única solución"
    )


class RealReturns(Response):
    """null: no consta de dónde salió el dinero de alguna criptomoneda."""

    total: Optional[RealReturn]
    crypto: Optional[RealReturn] = Field(description="Con las monedas estables")
    skins: RealReturn


class RealReturnModes(Response):
    gross: RealReturns
    net: RealReturns


class CashFlow(Response):
    """Dinero que entra en las cuentas que sigue la aplicación, o que sale de ellas."""

    id: str
    version: str
    kind: Literal["deposit", "withdrawal"]
    day: Optional[str]
    symbol: str
    amount: Number
    price: Number = Field(description="Precio unitario ese día, en price_currency")
    price_currency: Literal["EUR", "USD"]
    value_eur: Number
    counterparty: Counterparty
    location: Optional[str]
    note: Optional[str]
    imported: bool


class ContributionsResponse(Response):
    flows: list[CashFlow]
    from_purchases_eur: Number = Field(description="Aportado al comprar criptomonedas con dinero nuevo; no está en flows")
    from_sales_eur: Number = Field(description="Retirado al cobrar ventas de criptomonedas en el banco; no está en flows")


class OutsideBackup(Response):
    enabled: bool = Field(description="Hay una carpeta en BACKUP_COPY_DIR")
    last_at: Optional[str] = Field(description="Última copia que ha llegado allí; null si ninguna desde que arrancó la app")
    failed: bool = Field(description="La más reciente no ha podido llegar")


class PortfolioResponse(Response):
    api_version: int
    refreshing: bool = Field(description="El servidor está consultando cotizaciones en segundo plano")
    cryptos: list[CryptoInvestment]
    skins: list[SkinInvestment]
    stablecoins: list[StablecoinBalance]
    assets: list[Asset]
    places: list[Place] = Field(description="De más a menos valor y, al final, lo que está sin ubicar")
    known_places: list[str] = Field(description="Todos los lugares usados alguna vez, en orden de aparición")
    summary: Summary
    real_return: RealReturnModes
    price_movers: dict[ChangePeriod, PeriodMovers]
    min_skin_change_eur: Number = Field(description="Variación de precio a partir de la que una skin cuenta como movimiento")
    realized_trades: list[RealizedTrade]
    trash: list[TrashedPurchase]
    usd_eur_rate: Number
    usd_eur_rate_estimated: bool = Field(description="No se conoce ningún cambio real y se usa uno fijo")
    previous_day: Optional[str] = Field(description="Día (UTC) con el que se comparan hoy las skins; null sin histórico")
    history_since: Optional[str] = Field(description="Primer día (UTC) con precios de skins guardados")
    last_backup_at: Optional[str]
    outside_backup: OutsideBackup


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
    pnl_eur: Number
    pnl_percentage: Number
    crypto_value_eur: Number
    skins_value_eur: Number
    realized_pnl_eur: Number


class PriceHistoryResponse(Response):
    points: list[tuple[str, Number, Number]] = Field(
        description="Día (UTC), precio en euros y precio sin la comisión de venta; del más antiguo al más reciente"
    )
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
