export interface CryptoInvestment {
  id: number;
  coin_id: string;
  symbol: string;
  amount: number;
  buy_price: number;
  buy_price_eur: number;
  current_price_usd: number;
  current_price_eur: number;
  total_invested_eur: number;
  total_value_eur: number;
  pnl_eur: number;
  pnl_percentage: number;
}

export interface SkinInvestment {
  id: number;
  market_hash_name: string;
  wear: string | null;
  float_value: number | null;
  amount: number;
  buy_price_eur: number;
  precio_csfloat?: number | null;
  precio_steam?: number | null;
  precio_skinport?: number | null;
  external_prices?: Record<string, number>;
  price_steam_eur: number;
  price_real_eur: number;
  total_invested_eur: number;
  total_value_eur: number;
  pnl_eur: number;
  pnl_percentage: number;
}

export interface InversionesResponse {
  cryptos: CryptoInvestment[];
  skins: SkinInvestment[];
  realized_trades?: RealizedTrade[];
  usd_eur_rate?: number;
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
}

export interface PortfolioSummary {
  total_value_eur: number;
  total_invested_eur: number;
  total_pnl_eur: number;
  total_pnl_percentage: number;
  total_realized_pnl_eur?: number;
  usd_eur_rate?: number;
  crypto: {
    total_value_eur: number;
    total_invested_eur: number;
    pnl_eur: number;
    pnl_percentage: number;
    allocation_percentage: number;
    count: number;
  };
  skins: {
    total_value_eur: number;
    total_invested_eur: number;
    pnl_eur: number;
    pnl_percentage: number;
    allocation_percentage: number;
    count: number;
  };
}

export type TabId = 'overview' | 'crypto' | 'skins';

export type ServerStatus = 'checking' | 'online' | 'offline';

export type ValuationMode = 'gross' | 'net';

export interface NuevaCryptoPayload {
  tipo: 'crypto';
  coin_id: string;
  symbol: string;
  amount: number;
  buy_price: number; // En USD para el backend
}

export interface NuevaSkinPayload {
  tipo: 'skin';
  market_hash_name: string;
  wear?: string | null;
  float_value?: number | null;
  amount: number;
  buy_price: number; // En EUR para el backend
}

export type NuevaInversionPayload = NuevaCryptoPayload | NuevaSkinPayload;

export interface NuevaInversionResponse {
  message: string;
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
}

export interface RegistrarVentaPayload {
  amount_sold: number;
  sell_price: number;
}

export interface RegistrarVentaResponse {
  message: string;
  trade_id: number;
  pnl_eur: number;
  pnl_percentage: number;
  remaining_amount: number;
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
