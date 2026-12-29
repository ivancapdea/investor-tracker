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

/** Las que valen un euro; las demás, un dólar. */
export const isEuroStablecoin = (symbol: StablecoinSymbol) => symbol === 'EURC' || symbol === 'EURI';

export type TabId = 'overview' | 'crypto' | 'skins' | 'news';

export type ServerStatus = 'checking' | 'online' | 'offline';

export type ValuationMode = 'gross' | 'net';
