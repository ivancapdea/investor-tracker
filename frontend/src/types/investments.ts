import type { StablecoinSymbol } from './api';

/** Monedas estables que se pueden elegir. */
export const STABLECOIN_SYMBOLS: readonly StablecoinSymbol[] = [
  'USDT',
  'USDC',
  'DAI',
  'FDUSD',
  'PYUSD',
  'EURC',
  'EURI',
];

export interface DayChange {
  eur: number;
  pct: number;
  /** Con qué se compara: 'desde ayer', 'en 24 h'... */
  reference: string;
  /** Posiciones sin precio de referencia, no incluidas en la variación. */
  missing: number;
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

export type TabId = 'overview' | 'crypto' | 'skins' | 'news';

export type ServerStatus = 'checking' | 'online' | 'offline';

export type ValuationMode = 'gross' | 'net';
