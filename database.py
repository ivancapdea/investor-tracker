from sqlalchemy import create_engine, Column, Integer, String, Float, Text, DateTime, text
from sqlalchemy.orm import declarative_base, sessionmaker
from datetime import datetime
import json

# Configuración del motor SQLite
engine = create_engine('sqlite:///inversiones.db', echo=False)
Base = declarative_base()
SessionLocal = sessionmaker(bind=engine)

class CryptoInvestment(Base):
    __tablename__ = 'crypto_investments'
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    coin_id = Column(String, nullable=False) # ej: 'bitcoin', 'ethereum'
    symbol = Column(String, nullable=False)  # ej: 'BTC', 'ETH'
    amount = Column(Float, nullable=False)
    buy_price = Column(Float, nullable=False)
    # Columnas persistentes para almacenar las últimas cotizaciones válidas
    last_price_usd = Column(Float, nullable=True)
    last_price_eur = Column(Float, nullable=True)
    prices_updated_at = Column(DateTime, nullable=True)
    # ID resuelto y verificado de CoinGecko (ej: 'aster-2', 'verasity', 'sonic-3')
    coingecko_id = Column(String, nullable=True)

class SkinInvestment(Base):
    __tablename__ = 'skin_investments'
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    market_hash_name = Column(String, nullable=False) # ej: 'AK-47 | Redline' o 'Shattered Web Case'
    wear = Column(String, nullable=True)              # ej: 'Field-Tested'
    float_value = Column(Float, nullable=True)        # ej: 0.154
    amount = Column(Integer, nullable=False, default=1)
    buy_price = Column(Float, nullable=False)
    # Columnas persistentes para almacenar las últimas cotizaciones válidas
    last_csfloat_price = Column(Float, nullable=True)
    last_steam_price = Column(Float, nullable=True)
    last_skinport_price = Column(Float, nullable=True)
    # Precios de marketplaces secundarios en formato JSON (ej: {"Skinport": 4.55, "Buff163": 4.20})
    external_prices_json = Column(Text, nullable=True)
    # Fecha y hora de la última actualización exitosa de precios
    prices_updated_at = Column(DateTime, nullable=True)

    @property
    def external_prices(self) -> dict:
        """Devuelve los precios de marketplaces secundarios como un diccionario."""
        if self.external_prices_json:
            try:
                data = json.loads(self.external_prices_json)
                if isinstance(data, dict):
                    excluded = {"steam", "steammarket", "steamcommunity", "csfloat", "float"}
                    return {
                        k: v for k, v in data.items()
                        if "extern" not in k.lower()
                        and k.lower().replace("-", "").replace("_", "").replace(".", "").replace(" ", "") not in excluded
                        and v is not None and v > 0
                    }
                return {}
            except Exception:
                return {}
        return {}

    @property
    def full_market_hash_name(self) -> str:
        """
        Devuelve el market_hash_name exacto concatenado con su desgaste si existe.
        Ejemplos:
          - 'M4A1-S | Nightmare' con wear 'Field-Tested' -> 'M4A1-S | Nightmare (Field-Tested)'
          - 'Shattered Web Case' sin wear -> 'Shattered Web Case'
        """
        name = self.market_hash_name.strip()
        if self.wear and self.wear.strip():
            w = self.wear.strip()
            # Evitar duplicar si el nombre ya incluye el desgaste
            has_wear_already = any(ext in name for ext in ["(Factory New)", "(Minimal Wear)", "(Field-Tested)", "(Well-Worn)", "(Battle-Scarred)"])
            if not has_wear_already:
                return f"{name} ({w})"
        return name

class RealizedTrade(Base):
    __tablename__ = 'realized_trades'

    id = Column(Integer, primary_key=True, autoincrement=True)
    asset_type = Column(String, nullable=False) # 'crypto' o 'skin'
    asset_name = Column(String, nullable=False) # symbol (ej: 'BTC') o full_market_hash_name (ej: 'Shattered Web Case')
    detail = Column(String, nullable=True)      # coin_id en crypto o wear en skins
    amount_sold = Column(Float, nullable=False)
    buy_price_eur = Column(Float, nullable=False)  # coste unitario en EUR
    sell_price_eur = Column(Float, nullable=False) # precio unitario de venta en EUR
    pnl_eur = Column(Float, nullable=False)        # beneficio o pérdida neta en EUR
    pnl_percentage = Column(Float, nullable=False)
    sold_at = Column(DateTime, default=datetime.utcnow)

class AppSetting(Base):
    __tablename__ = 'app_settings'

    key = Column(String, primary_key=True)
    value = Column(String, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow)


class PortfolioSnapshot(Base):
    __tablename__ = 'portfolio_snapshots'

    id = Column(Integer, primary_key=True, autoincrement=True)
    date = Column(String, unique=True, index=True, nullable=False)  # formato ISO 'YYYY-MM-DD'
    total_value_eur = Column(Float, nullable=False)                 # valoración bruta total en EUR
    min_value_eur = Column(Float, nullable=True)                    # mínimo intradía en EUR
    max_value_eur = Column(Float, nullable=True)                    # máximo intradía en EUR
    total_invested_eur = Column(Float, nullable=False)              # capital invertido total en EUR
    crypto_value_eur = Column(Float, nullable=False)                # valoración bruta de criptos en EUR
    skins_value_eur = Column(Float, nullable=False)                 # valoración bruta de CS2 skins en EUR
    realized_pnl_eur = Column(Float, nullable=False, default=0.0)   # PnL realizado acumulado hasta esa fecha
    created_at = Column(DateTime, default=datetime.utcnow)

# Crear las tablas en la base de datos si no existen y realizar migraciones automáticas
def init_db():
    Base.metadata.create_all(engine)
    # Migración de columnas de caché si no existen en SQLite
    try:
        with engine.connect() as conn:
            # 1. Columnas de caché para skin_investments
            cursor_skins = conn.execute(text("PRAGMA table_info(skin_investments);")).fetchall()
            existing_skin_cols = [row[1] for row in cursor_skins]
            new_skin_columns = [
                ("last_csfloat_price", "FLOAT"),
                ("last_steam_price", "FLOAT"),
                ("last_skinport_price", "FLOAT"),
                ("external_prices_json", "TEXT"),
                ("prices_updated_at", "DATETIME"),
            ]
            for col_name, col_type in new_skin_columns:
                if col_name not in existing_skin_cols:
                    conn.execute(text(f"ALTER TABLE skin_investments ADD COLUMN {col_name} {col_type};"))
                    print(f"[DB] Columna '{col_name}' añadida a 'skin_investments'.")

            # 2. Columnas de caché para crypto_investments
            cursor_crypto = conn.execute(text("PRAGMA table_info(crypto_investments);")).fetchall()
            existing_crypto_cols = [row[1] for row in cursor_crypto]
            new_crypto_columns = [
                ("last_price_usd", "FLOAT"),
                ("last_price_eur", "FLOAT"),
                ("prices_updated_at", "DATETIME"),
                ("coingecko_id", "TEXT"),
            ]
            for col_name, col_type in new_crypto_columns:
                if col_name not in existing_crypto_cols:
                    conn.execute(text(f"ALTER TABLE crypto_investments ADD COLUMN {col_name} {col_type};"))
                    print(f"[DB] Columna '{col_name}' añadida a 'crypto_investments'.")

            # 3. Columnas de rango intradía para portfolio_snapshots
            cursor_snaps = conn.execute(text("PRAGMA table_info(portfolio_snapshots);")).fetchall()
            existing_snap_cols = [row[1] for row in cursor_snaps]
            new_snap_columns = [
                ("min_value_eur", "FLOAT"),
                ("max_value_eur", "FLOAT"),
            ]
            for col_name, col_type in new_snap_columns:
                if col_name not in existing_snap_cols:
                    conn.execute(text(f"ALTER TABLE portfolio_snapshots ADD COLUMN {col_name} {col_type};"))
                    print(f"[DB] Columna '{col_name}' añadida a 'portfolio_snapshots'.")

            conn.commit()
    except Exception as e:
        print(f"[DB] Error durante la comprobación de esquema: {e}")

if __name__ == "__main__":
    init_db()
    print("Base de datos inicializada correctamente.")
