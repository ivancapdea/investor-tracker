export interface CryptoInvestment {
  id: number;
  coin_id: string;
  symbol: string;
  amount: number;
  buy_price: number;
  buy_price_eur: number;
  /** True si el cambio USD/EUR de la compra no corresponde a una fecha conocida. */
  buy_fx_estimated: boolean;
  buy_date: string | null;
  fee_eur: number;
  prices_updated_at: string | null;
  /** Precio de referencia para la variación diaria; null si no se conoce. */
  previous_price_eur: number | null;
  current_price_usd: number;
  current_price_eur: number;
  total_invested_eur: number;
  total_value_eur: number;
  pnl_eur: number;
  pnl_percentage: number;
}

export type SkinPriceSource = 'csfloat' | 'steam' | 'external' | 'none';

export interface SkinInvestment {
  id: number;
  market_hash_name: string;
  wear: string | null;
  float_value: number | null;
  amount: number;
  buy_price_eur: number;
  buy_date: string | null;
  fee_eur: number;
  prices_updated_at: string | null;
  /** Precio de referencia para la variación diaria; null si no se conoce. */
  previous_price_eur: number | null;
  precio_csfloat?: number | null;
  precio_steam?: number | null;
  precio_skinport?: number | null;
  external_prices?: Record<string, number>;
  price_steam_eur: number;
  price_real_eur: number;
  price_source: SkinPriceSource;
  total_invested_eur: number;
  total_value_eur: number;
  pnl_eur: number;
  pnl_percentage: number;
}

export interface InversionesResponse {
  api_version?: number;
  /** True mientras el servidor consulta cotizaciones en segundo plano. */
  refreshing: boolean;
  cryptos: CryptoInvestment[];
  skins: SkinInvestment[];
  realized_trades?: RealizedTrade[];
  usd_eur_rate?: number;
  /** Día (UTC) con el que se compara la variación diaria; null si aún no hay histórico. */
  previous_day: string | null;
}

export interface DayChange {
  eur: number;
  pct: number;
  since: string;
  /** Posiciones sin precio de referencia, no incluidas en la variación. */
  missing: number;
}

export interface RealizedTrade {
  id: number;
  asset_type: 'crypto' | 'skin';
  asset_name: string;
  detail: string | null;
  amount_sold: number;
  buy_price_eur: number;
  sell_price_eur: number;
  pnl_eur: number;
  pnl_percentage: number;
  sold_at: string | null;
  buy_date: string | null;
  fees_eur: number;
}

export interface AssetTypeSummary {
  total_value_eur: number;
  total_invested_eur: number;
  pnl_eur: number;
  pnl_percentage: number;
  allocation_percentage: number;
  count: number;
}

export interface PortfolioSummary {
  total_value_eur: number;
  total_invested_eur: number;
  total_pnl_eur: number;
  total_pnl_percentage: number;
  total_realized_pnl_eur?: number;
  day_change: DayChange | null;
  usd_eur_rate?: number;
  crypto: AssetTypeSummary;
  skins: AssetTypeSummary;
}

export type TabId = 'overview' | 'crypto' | 'skins';

export type ServerStatus = 'checking' | 'online' | 'offline';

export type ValuationMode = 'gross' | 'net';

export interface NuevaCryptoPayload {
  tipo: 'crypto';
  coin_id: string;
  symbol: string;
  amount: number;
  buy_price: number;
  buy_currency: 'EUR' | 'USD';
  buy_date?: string | null;
  fee_eur?: number;
}

export interface NuevaSkinPayload {
  tipo: 'skin';
  market_hash_name: string;
  wear?: string | null;
  float_value?: number | null;
  amount: number;
  buy_price: number; // En EUR para el backend
  buy_date?: string | null;
  fee_eur?: number;
}

export type NuevaInversionPayload = NuevaCryptoPayload | NuevaSkinPayload;

export interface NuevaInversionResponse {
  message: string;
  warning?: string | null;
  id: number;
  tipo: 'crypto' | 'skin';
}

export interface EditarInversionPayload {
  amount: number;
  buy_price: number;
  symbol?: string;
  coin_id?: string;
  market_hash_name?: string;
  wear?: string | null;
  float_value?: number | null;
  buy_date?: string | null;
  fee_eur?: number;
}

export interface RegistrarVentaPayload {
  amount_sold: number;
  sell_price: number;
  sold_on?: string | null;
  fee_eur?: number;
}

export interface RegistrarVentaResponse {
  message: string;
  warning?: string | null;
  trade_id: number;
  pnl_eur: number;
  pnl_percentage: number;
  remaining_amount: number;
}

export interface RestoreResponse {
  message: string;
  previous_backup: string | null;
  cryptos: number;
  skins: number;
  realized_trades: number;
  portfolio_snapshots: number;
}

export interface PortfolioSnapshot {
  id?: number;
  date: string;
  total_value_eur: number;
  min_value_eur?: number | null;
  max_value_eur?: number | null;
  total_invested_eur: number;
  crypto_value_eur: number;
  skins_value_eur: number;
  realized_pnl_eur: number;
}
