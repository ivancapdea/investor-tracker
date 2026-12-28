export type ChangePeriod = '1d' | '7d' | '30d';

/** Variación del precio de mercado (%) en los períodos en que se conoce. */
export type PriceChanges = Partial<
  Record<ChangePeriod, { pct: number; steam_pct: number | null }>
>;

/** Registro que se puede modificar. */
interface Versioned {
  /** Cambia al editarlo o venderlo. Se devuelve al modificarlo: si no es la actual, el servidor lo rechaza (409). */
  version: string;
}

export interface CryptoInvestment extends Versioned {
  id: string;
  /** Identifica el activo en las alertas: es la misma en todas sus compras. */
  asset_key: string;
  coin_id: string;
  symbol: string;
  amount: number;
  buy_price: number;
  buy_price_eur: number;
  /** Precio unitario pagado si la compra se registró en euros; null si fue en dólares. */
  paid_price_eur: number | null;
  /** True si el cambio USD/EUR de la compra no corresponde a una fecha conocida. */
  buy_fx_estimated: boolean;
  buy_date: string | null;
  fee_eur: number;
  prices_updated_at: string | null;
  /** True si el precio que se muestra es antiguo porque no se ha podido actualizar. */
  price_stale: boolean;
  /** Precio de hace 24 h, o de compra si es de hoy; null si no se conoce. */
  previous_price_eur: number | null;
  price_changes: PriceChanges;
  current_price_usd: number;
  current_price_eur: number;
  total_invested_eur: number;
  total_value_eur: number;
  pnl_eur: number;
  pnl_percentage: number;
}

export type SkinPriceSource = 'csfloat' | 'steam' | 'external' | 'none';

export interface SkinInvestment extends Versioned {
  id: string;
  asset_key: string;
  market_hash_name: string;
  wear: string | null;
  float_value: number | null;
  amount: number;
  buy_price_eur: number;
  buy_date: string | null;
  fee_eur: number;
  prices_updated_at: string | null;
  /** True si el precio que se muestra es antiguo porque no se ha podido actualizar. */
  price_stale: boolean;
  /** Precio del último día anterior a hoy, o de compra si es posterior; null si no se conoce. */
  previous_price_eur: number | null;
  price_changes: PriceChanges;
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

/** Monedas estables admitidas por el servidor. */
export const STABLECOIN_SYMBOLS = ['USDT', 'USDC', 'DAI', 'FDUSD', 'PYUSD', 'EURC', 'EURI'] as const;
export type StablecoinSymbol = (typeof STABLECOIN_SYMBOLS)[number];

export interface SaldoEstablePayload {
  symbol: StablecoinSymbol;
  amount: number;
  /** Exchange o monedero donde está. */
  location: string | null;
}

export interface StablecoinBalance extends SaldoEstablePayload, Versioned {
  id: number;
  price_eur: number;
  value_eur: number;
}

export interface InversionesResponse {
  api_version?: number;
  /** True mientras el servidor consulta cotizaciones en segundo plano. */
  refreshing: boolean;
  cryptos: CryptoInvestment[];
  skins: SkinInvestment[];
  stablecoins: StablecoinBalance[];
  realized_trades?: RealizedTrade[];
  trash: TrashedPurchase[];
  usd_eur_rate?: number;
  /** True si no se conoce ningún cambio real y se usa uno fijo. */
  usd_eur_rate_estimated: boolean;
  /** Día (UTC) con el que se comparan hoy las skins; null si aún no hay histórico. */
  previous_day: string | null;
  /** Primer día (UTC) con precios de skins guardados. */
  history_since: string | null;
  /** Última copia de seguridad diaria; null si todavía no hay ninguna. */
  last_backup_at: string | null;
}

/** Activo de la cartera para el que se puede crear una alerta. */
export interface AlertAsset {
  asset_type: 'crypto' | 'skin';
  asset_key: string;
  asset_name: string;
  price_eur: number;
}

export interface NuevaAlertaPayload {
  asset_type: 'crypto' | 'skin';
  asset_key: string;
  target_eur: number;
}

/** Alerta activa. Desaparece al saltar y queda como aviso. */
export interface PriceAlert {
  id: number;
  asset_type: 'crypto' | 'skin';
  asset_key: string;
  asset_name: string;
  direction: 'up' | 'down';
  target_eur: number;
  /** null si el activo ya no está en la cartera. */
  price_eur: number | null;
}

export interface AlertEvent {
  id: number;
  /** 'target': llegó al precio de una alerta; 'move': movimiento brusco. */
  kind: 'target' | 'move';
  asset_type: 'crypto' | 'skin';
  asset_key: string;
  asset_name: string;
  direction: 'up' | 'down';
  price_eur: number;
  target_eur: number | null;
  change_pct: number | null;
  /** Día con el que se compara el movimiento; null = hace 24 h. */
  since: string | null;
  is_read: boolean;
  created_at: string;
}

export interface AlertSettings {
  moves_enabled: boolean;
  crypto_pct: number;
  skin_pct: number;
  windows_enabled: boolean;
}

export interface AlertasResponse {
  settings: AlertSettings;
  unread: number;
  events: AlertEvent[];
  alerts: PriceAlert[];
  assets: AlertAsset[];
}

/** De dónde sale el histórico de precios de un activo; 'app' son los guardados por la aplicación. */
export type PriceHistorySource = 'binance' | 'kucoin' | 'coingecko' | 'csfloat' | 'app';

export interface PriceHistoryResponse {
  /** Precio en euros de cada día (UTC), del más antiguo al más reciente. */
  points: [day: string, priceEur: number][];
  sources: PriceHistorySource[];
}

export interface DayChange {
  eur: number;
  pct: number;
  /** Con qué se compara: 'desde ayer', 'en 24 h'... */
  reference: string;
  /** Posiciones sin precio de referencia, no incluidas en la variación. */
  missing: number;
}

export interface RealizedTrade {
  id: string;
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

/** Compra eliminada que todavía se puede restaurar. */
export interface TrashedPurchase {
  id: string;
  asset_type: 'crypto' | 'skin';
  asset_name: string;
  amount: number;
  buy_price_eur: number;
  buy_date: string | null;
  deleted_at: string;
  /** Cuándo se eliminará sola definitivamente. */
  purge_at: string;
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
  id: string;
  tipo: 'crypto' | 'skin';
}

export interface EditarInversionPayload {
  version: string;
  amount: number;
  buy_price: number;
  symbol?: string;
  coin_id?: string;
  market_hash_name?: string;
  wear?: string | null;
  float_value?: number | null;
  buy_date?: string | null;
  fee_eur?: number;
  /** El usuario ha visto que cambia el beneficio de ventas ya registradas. */
  confirm_sales_change?: boolean;
}

export interface FechasCompraResponse {
  message: string;
  warning: string | null;
  /** Variación del coste total en euros al usar el cambio de cada día. */
  cost_change_eur: number;
}

export interface RegistrarVentaPayload {
  version: string;
  amount_sold: number;
  sell_price: number;
  sold_on?: string | null;
  fee_eur?: number;
}

export interface RegistrarVentaResponse {
  message: string;
  warning?: string | null;
  trade_id: string;
  pnl_eur: number;
  pnl_percentage: number;
  remaining_amount: number;
}

export interface RestoreResponse {
  message: string;
  warning: string | null;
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
