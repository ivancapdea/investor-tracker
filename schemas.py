from typing import Optional, Literal
from pydantic import BaseModel, Field


class NuevaInversion(BaseModel):
    """Esquema de entrada para registrar una nueva posición de Crypto o CS2 Skin."""

    tipo: Literal["crypto", "skin"] = Field(..., description="Tipo de activo: 'crypto' o 'skin'")
    # Campos para Crypto
    coin_id: Optional[str] = Field(None, description="Identificador para la API (ej: 'bitcoin', 'ethereum')")
    symbol: Optional[str] = Field(None, description="Ticker de la moneda (ej: 'BTC', 'ETH')")
    # Campos para Skin
    market_hash_name: Optional[str] = Field(None, description="Nombre de mercado de Steam del item")
    wear: Optional[str] = Field(None, description="Exterior/desgaste (ej: 'Field-Tested')")
    float_value: Optional[float] = Field(None, description="Float del arma (opcional)")
    # Campos comunes
    amount: float = Field(..., gt=0, description="Cantidad adquirida")
    buy_price: float = Field(..., ge=0, description="Precio unitario de compra (USD para crypto, EUR para skins)")


class EditarInversion(BaseModel):
    """Esquema de entrada para actualizar una posición existente."""

    amount: float = Field(..., gt=0, description="Cantidad")
    buy_price: float = Field(..., ge=0, description="Precio unitario de compra (USD para crypto, EUR para skins)")
    symbol: Optional[str] = Field(None, description="Ticker de la moneda (ej: 'BTC', 'ETH')")
    coin_id: Optional[str] = Field(None, description="Identificador CoinGecko (ej: 'bitcoin')")
    market_hash_name: Optional[str] = Field(None, description="Nombre de mercado de Steam del item")
    wear: Optional[str] = Field(None, description="Exterior/desgaste (ej: 'Field-Tested')")
    float_value: Optional[float] = Field(None, description="Float del arma (opcional)")


class RegistrarVenta(BaseModel):
    """Esquema de entrada para registrar una venta parcial o total."""

    amount_sold: float = Field(..., gt=0, description="Cantidad a vender")
    sell_price: float = Field(..., ge=0, description="Precio unitario de venta (USD para crypto, EUR para skins)")
