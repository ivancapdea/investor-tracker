from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Literal, Optional, Union

from pydantic import AfterValidator, BaseModel, ConfigDict, Discriminator, Field, Tag, field_validator, model_validator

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
type StablecoinSymbol = Literal["USDT", "USDC", "DAI", "FDUSD", "PYUSD", "EURC", "EURI"]
type Counterparty = Literal["bank", "own_wallet", "spending", "unknown"]
FloatSkin = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]


# Identifica los datos que mostraba la página: si el registro ha cambiado desde entonces, no se modifica
Version = Annotated[str, Field(description="version del registro en GET /api/inversiones")]


class AjusteSaldo(BaseModel):
    """Parte de un saldo de moneda estable que se gasta en una compra o que aumenta con una venta."""

    id: int
    version: Version
    amount: Cantidad = Field(..., description="Monedas que se restan o se suman")


def _empty_is_none(value: Optional[str]) -> Optional[str]:
    return (value or "").strip() or None


Lugar = Annotated[Optional[str], Field(max_length=40), AfterValidator(_empty_is_none)]


class SaldoNuevo(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    symbol: StablecoinSymbol
    amount: Cantidad = Field(..., description="Cantidad de monedas")
    location: Lugar = Field(None, description="Dónde está guardada (ej: 'KuCoin')")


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
    new_money: bool = Field(False, description="Crypto pagada con dinero nuevo y no con saldo de la cuenta: cuenta como aportación")
    balance: Optional[AjusteSaldo] = Field(None, description="Saldo con el que se pagó la crypto: se le resta en la misma operación")
    location: Lugar = Field(None, description="Dónde queda la crypto (ej: 'KuCoin')")

    @model_validator(mode="after")
    def _paid_in_one_way(self):
        if self.balance and (self.new_money or self.tipo == "skin"):
            raise ValueError("Una compra pagada con dinero nuevo no descuenta ningún saldo.")
        if self.location and self.tipo == "skin":
            raise ValueError("Una skin no está en ninguna cuenta.")
        return self


# Sin ella, un cambio que modifica el beneficio de ventas ya registradas se rechaza con code "confirm_sales_change"
Confirmacion = Annotated[bool, Field(description="Guardar aunque cambie el beneficio de las ventas de la compra")]


class EditarInversion(BaseModel):
    """
    Esquema de entrada para actualizar una posición existente.
    Un campo opcional ausente se conserva; enviado como null, se borra.
    """

    version: Version
    amount: Cantidad = Field(..., description="Cantidad que queda, sin lo vendido")
    buy_price: Importe = Field(..., description="Precio unitario de compra (USD para crypto, EUR para skins)")
    symbol: Optional[str] = Field(None, description="Ticker de la moneda (ej: 'BTC', 'ETH')")
    coin_id: Optional[str] = Field(None, description="Identificador CoinGecko (ej: 'bitcoin')")
    market_hash_name: Optional[str] = Field(None, description="Nombre de mercado de Steam del item")
    wear: Optional[str] = Field(None, description="Exterior/desgaste (ej: 'Field-Tested')")
    float_value: Optional[FloatSkin] = Field(None, description="Float del arma (opcional)")
    buy_date: Optional[FechaPasada] = Field(None, description="Fecha de compra")
    fee_eur: Optional[Importe] = Field(None, description="Comisión de compra de lo que queda, en EUR")
    new_money: Optional[bool] = Field(None, description="Crypto pagada con dinero nuevo. Se conserva si se omite")
    confirm_sales_change: Confirmacion = False


class FechaCompra(BaseModel):
    id: str
    version: Version
    buy_date: FechaPasada


class FechasCompra(BaseModel):
    """Fechas de compra de varias posiciones de cripto a la vez."""

    fechas: list[FechaCompra] = Field(..., min_length=1, max_length=1000)
    confirm_sales_change: Confirmacion = False


class SaldoEstable(SaldoNuevo):
    """Esquema de entrada para crear o actualizar el saldo de una moneda estable."""

    external: bool = Field(
        False, description="Lo que aumenta o disminuye el saldo es dinero que entra en la cuenta o sale de ella: se apunta como tal"
    )


class EditarSaldoEstable(SaldoEstable):
    version: Version


def _check_euro(symbol: Optional[str], price: Decimal, currency: str) -> None:
    if symbol == "EUR" and (price != 1 or currency != "EUR"):
        raise ValueError("Un euro vale un euro: no lleva precio.")


class Aportacion(BaseModel):
    """Dinero que entra en las cuentas que sigue la aplicación o que sale de ellas."""

    model_config = ConfigDict(str_strip_whitespace=True)

    kind: Literal["deposit", "withdrawal"] = Field(..., description="'deposit': entra; 'withdrawal': sale")
    day: Optional[FechaPasada] = Field(None, description="Día en que se movió")
    amount: Cantidad = Field(..., description="Cantidad, en symbol")
    symbol: str = Field("EUR", min_length=1, max_length=12, description="'EUR' o la criptomoneda que se movió")
    price: Cantidad = Field(Decimal(1), description="Precio unitario ese día, en price_currency")
    price_currency: Literal["EUR", "USD"] = "EUR"
    counterparty: Counterparty = Field(..., description="De dónde viene o adónde va")
    location: Optional[str] = Field(None, max_length=40, description="Cuenta en la que entra o de la que sale")
    note: Optional[str] = Field(None, max_length=200)

    @field_validator("location", "note")
    @classmethod
    def _empty_is_none(cls, value: Optional[str]) -> Optional[str]:
        return value or None

    @model_validator(mode="after")
    def _a_euro_is_a_euro(self):
        self.symbol = self.symbol.upper()
        _check_euro(self.symbol, self.price, self.price_currency)
        return self


class EditarAportacion(Aportacion):
    version: Version


class NuevoTraspaso(BaseModel):
    """Monedas que pasan de una cuenta propia a otra. Lo que sale y no llega es la comisión."""

    asset_type: Literal["crypto", "cash"] = Field(..., description="'cash': una moneda estable")
    asset_key: str = Field(..., min_length=1, max_length=200, description="asset_key de la criptomoneda o símbolo de la estable")
    sent: Cantidad
    received: Cantidad
    origin: Lugar = Field(None, description="null: no se sabía dónde estaba")
    destination: Annotated[str, Field(max_length=40)]
    day: Optional[FechaPasada] = Field(None, description="Hoy si se omite")

    @field_validator("destination")
    @classmethod
    def _has_a_name(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Falta el lugar al que llega.")
        return value.strip()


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
    to_bank: bool = Field(False, description="Crypto cobrada en el banco y no como saldo de la cuenta: cuenta como retirada")
    balance: Optional[AjusteSaldo | SaldoNuevo] = Field(
        None, description="Saldo en el que se cobró la crypto, ya existente o nuevo: se le suma en la misma operación"
    )
    location: Lugar = Field(None, description="De dónde sale la crypto vendida; null si no se indica")

    @model_validator(mode="after")
    def _collected_in_one_place(self):
        if self.balance and self.to_bank:
            raise ValueError("Lo que se cobra en el banco no aumenta ningún saldo.")
        return self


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
    amount_sold: Cantidad
    buy_price_eur: Importe
    sell_price_eur: Importe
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
    amount_sold: int = Field(gt=0)
    undo: Optional[SkinUndo] = None


TradeBackup = Annotated[Union[CryptoTradeBackup, SkinTradeBackup], Field(discriminator="asset_type")]


class SnapshotBackup(_BackupRow):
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


class CopiaAntigua(_BackupRow):
    """Formato 1: una lista de compras y otra de ventas. Hasta la versión 13 de la API."""

    usd_eur_rate: Optional[Cantidad] = None
    crypto_investments: list[CryptoBackup]
    skin_investments: list[SkinBackup]
    realized_trades: list[TradeBackup]
    portfolio_snapshots: list[SnapshotBackup]
    # Ausentes en las más antiguas. Las monedas estables son patrimonio y se sustituyen siempre;
    # las alertas actuales se conservan
    stablecoin_balances: Optional[list[StablecoinBackup]] = None
    price_history: Optional[list[PriceHistoryBackup]] = None
    price_alerts: Optional[list[PriceAlertBackup]] = None


class MovimientoCopia(_BackupRow):
    """Véase Movement en dominio/libro.py, que comprueba además que los movimientos encajen entre sí."""

    id: str = Field(min_length=1)
    kind: Literal["purchase", "sale", "correction", "void", "deposit", "withdrawal", "transfer"]
    lot_id: str
    target_id: Optional[str] = None
    group_id: Optional[str] = None
    asset_type: Literal["crypto", "skin", "cash"]
    recorded_at: datetime
    operation_on: Optional[date] = None
    operation_at: Optional[datetime] = None
    coin_id: Optional[str] = None
    symbol: Optional[str] = None
    market_hash_name: Optional[str] = None
    wear: Optional[str] = None
    float_value: Optional[float] = None
    quantity: Optional[Cantidad] = None
    unit_price: Optional[Importe] = None
    currency: Optional[Literal["USD", "EUR"]] = None
    fee_eur: Importe = Decimal(0)
    fx_rate: Optional[Cantidad] = None
    fx_source: Optional[Literal["historical", "current", "estimated", "migration"]] = None
    origin: str = "user"
    external_id: Optional[str] = None
    counterparty: Optional[Counterparty] = None
    location: Optional[str] = None
    note: Optional[str] = None
    destination: Optional[str] = None
    received: Optional[Cantidad] = None

    @model_validator(mode="after")
    def _has_its_data(self):
        if self.kind == "void":
            return self
        if self.kind == "transfer":
            return self._as_transfer()
        if self.quantity is None or self.unit_price is None or self.currency is None:
            raise ValueError("Falta la cantidad, el precio o la moneda.")
        if self.kind != "correction" and (self.asset_type == "cash") != (self.kind in ("deposit", "withdrawal")):
            raise ValueError("El tipo de movimiento no corresponde al activo.")
        if self.asset_type == "cash":
            if not self.counterparty:
                raise ValueError("Falta de dónde viene o adónde va el dinero.")
            _check_euro(self.symbol, self.unit_price, self.currency)
        elif self.counterparty and (self.asset_type, self.counterparty) != ("crypto", "bank"):
            raise ValueError("Solo una criptomoneda puede indicar que se pagó con dinero nuevo o se cobró en el banco.")
        if self.asset_type == "skin" and (self.quantity != int(self.quantity) or self.currency != "EUR"):
            raise ValueError("Las skins van en unidades enteras y en euros.")
        if self.operation_on and self.operation_at and abs((self.operation_at.date() - self.operation_on).days) > 1:
            raise ValueError("El día y la hora de una operación no coinciden.")  # uno es local y la otra, UTC
        # La compra, o una corrección suya
        if self.lot_id in (self.id, self.target_id):
            named = {"crypto": self.coin_id and self.symbol, "skin": self.market_hash_name, "cash": self.symbol}[self.asset_type]
            if not named:
                raise ValueError("Falta el nombre del activo.")
        return self

    def _as_transfer(self):
        if self.quantity is None or self.asset_type == "skin":
            raise ValueError("Un traspaso necesita una cantidad de una moneda.")
        if self.lot_id == self.id and not (self.operation_on and self.received and self.destination and self.symbol and (self.coin_id or self.asset_type == "cash")):
            raise ValueError("A un traspaso le falta el día, la moneda, el lugar al que llega o lo que llega.")
        return self


class CotizacionCopia(_BackupRow):
    asset_type: Literal["crypto", "skin"]
    asset_key: str
    updated_at: Optional[datetime] = None
    coingecko_id: Optional[str] = None
    price_usd: Optional[Numero] = None
    price_eur: Optional[Numero] = None
    price_changes: dict[str, float] = {}
    csfloat_price: Optional[Numero] = None
    steam_price: Optional[Numero] = None
    skinport_price: Optional[Numero] = None
    external_prices: dict[str, Numero] = {}
    price_dates: dict[str, datetime] = {}


class CopiaSeguridad(_BackupRow):
    format: Literal[2, 3, 4]  # desde el 3, con las aportaciones y retiradas; desde el 4, con los traspasos
    movements: list[MovimientoCopia]
    quotes: list[CotizacionCopia]
    portfolio_snapshots: list[SnapshotBackup]
    stablecoin_balances: list[StablecoinBackup]
    price_history: list[PriceHistoryBackup]
    price_alerts: list[PriceAlertBackup]


Copia = Annotated[
    Union[Annotated[CopiaAntigua, Tag("1")], Annotated[CopiaSeguridad, Tag("libro")]],
    Discriminator(
        lambda copy: {"1": "1", "2": "libro", "3": "libro", "4": "libro"}.get(str(copy.get("format", 1))) if isinstance(copy, dict) else None,
        custom_error_type="backup_format",
        custom_error_message="El archivo no es una copia de esta aplicación o es de una versión posterior.",
    ),
]
