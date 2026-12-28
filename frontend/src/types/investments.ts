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

export type TabId = 'overview' | 'crypto' | 'skins' | 'news';

export type ServerStatus = 'checking' | 'online' | 'offline';

export type ValuationMode = 'gross' | 'net';
