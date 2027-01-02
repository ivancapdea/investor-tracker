// Generado por generar_tipos.py a partir de la API: no lo edites a mano.

/** Parte de un saldo de moneda estable que se gasta en una compra o que aumenta con una venta. */
export interface AjusteSaldo {
  id: number;
  /** version del registro en GET /api/inversiones */
  version: string;
  /** Monedas que se restan o se suman */
  amount: number;
}

export interface AjustesAlertas {
  /** Avisar de movimientos bruscos en un día */
  moves_enabled: boolean;
  crypto_pct: number;
  skin_pct: number;
  /** Mostrar también una notificación de Windows */
  windows_enabled: boolean;
}

/** Activo de la cartera para el que se puede crear una alerta. */
export interface AlertAsset {
  asset_type: AssetType;
  asset_key: string;
  asset_name: string;
  price_eur: number;
}

export interface AlertEvent {
  id: number;
  /** 'target': llegó al precio de una alerta; 'move': movimiento brusco */
  kind: 'target' | 'move';
  asset_type: AssetType;
  asset_key: string;
  asset_name: string;
  direction: 'up' | 'down';
  price_eur: number;
  target_eur: number | null;
  change_pct: number | null;
  /** Día con el que se compara el movimiento; null = hace 24 h */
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

export interface AlertsResponse {
  settings: AlertSettings;
  unread: number;
  events: AlertEvent[];
  alerts: PriceAlert[];
  assets: AlertAsset[];
}

export interface AllocationSlice {
  /** null: los activos menores, juntos */
  name: string | null;
  value_eur: number;
  percentage: number;
}

/** Dinero que entra en las cuentas que sigue la aplicación o que sale de ellas. */
export interface Aportacion {
  /** 'deposit': entra; 'withdrawal': sale */
  kind: 'deposit' | 'withdrawal';
  /** Día en que se movió */
  day?: string | null;
  /** Cantidad, en symbol */
  amount: number;
  /** 'EUR' o la criptomoneda que se movió */
  symbol?: string;
  /** Precio unitario ese día, en price_currency */
  price?: number;
  price_currency?: 'EUR' | 'USD';
  /** De dónde viene o adónde va */
  counterparty: Counterparty;
  /** Cuenta en la que entra o de la que sale */
  location?: string | null;
  note?: string | null;
}

/** Un activo con todas sus compras. */
export interface Asset {
  asset_type: AssetType;
  asset_key: string;
  asset_name: string;
  amount: number;
  /** Precio medio de compra, sin comisiones */
  buy_price_eur: number;
  /** El mismo en USD; null en skins */
  buy_price_usd: number | null;
  /** Coste medio de una unidad, con comisiones */
  average_cost_eur: number;
  total_invested_eur: number;
  gross: AssetFigures;
  net: AssetFigures;
}

export interface AssetFigures {
  /** Sin cotización, el coste */
  value_eur: number;
  pnl_eur: number;
  pnl_percentage: number;
  /** Precio unitario; 0 sin cotización */
  price_eur: number;
  /** Solo en criptomonedas */
  price_usd?: number | null;
  /** Cuánto tiene que variar el precio para recuperar el coste; null sin cotización */
  break_even_percentage: number | null;
}

export type AssetType = 'crypto' | 'skin';

export interface BackupRestored {
  message: string;
  warning: string | null;
  /** Archivo con lo que había antes */
  previous_backup: string | null;
  cryptos: number;
  skins: number;
  realized_trades: number;
  portfolio_snapshots: number;
}

export interface BuyDatesSaved {
  message: string;
  warning: string | null;
  /** Variación del coste total al usar el cambio de cada día */
  cost_change_eur: number;
}

/** Dinero que entra en las cuentas que sigue la aplicación, o que sale de ellas. */
export interface CashFlow {
  id: string;
  version: string;
  kind: 'deposit' | 'withdrawal';
  day: string | null;
  symbol: string;
  amount: number;
  /** Precio unitario ese día, en price_currency */
  price: number;
  price_currency: 'EUR' | 'USD';
  value_eur: number;
  counterparty: Counterparty;
  location: string | null;
  note: string | null;
  imported: boolean;
}

export type ChangePeriod = '1d' | '7d' | '30d';

export interface ContributionsResponse {
  flows: CashFlow[];
  /** Aportado al comprar criptomonedas con dinero nuevo; no está en flows */
  from_purchases_eur: number;
  /** Retirado al cobrar ventas de criptomonedas en el banco; no está en flows */
  from_sales_eur: number;
}

export type Counterparty = 'bank' | 'own_wallet' | 'spending' | 'unknown';

export interface CreatedRecord {
  message: string;
  id: number;
}

export interface CryptoFigures {
  /** Sin cotización, el coste */
  value_eur: number;
  pnl_eur: number;
  pnl_percentage: number;
  /** Precio unitario; 0 sin cotización */
  price_eur: number;
  price_usd: number;
}

export interface CryptoInvestment {
  id: string;
  /** Se devuelve al modificarla: si ya no es la actual, el servidor lo rechaza (409) */
  version: string;
  /** Identifica el activo: es la misma en todas sus compras */
  asset_key: string;
  asset_name: string;
  /** Precio unitario, sin comisiones */
  buy_price_eur: number;
  buy_date: string | null;
  fee_eur: number;
  /** Lo que cuestan además del precio: fee_eur y las unidades perdidas en traspasos */
  added_cost_eur: number;
  prices_updated_at: string | null;
  /** El precio es antiguo porque no se ha podido actualizar */
  price_stale: boolean;
  /** Precio con el que se compara hoy, o el de compra si es posterior; null si no se conoce */
  previous_price_eur: number | null;
  price_changes: Partial<Record<ChangePeriod, PriceChange>>;
  /** Coste, con comisiones */
  total_invested_eur: number;
  coin_id: string;
  coingecko_id: string | null;
  symbol: string;
  amount: number;
  /** Precio unitario en USD */
  buy_price: number;
  /** Precio unitario si se registró en euros; null si fue en dólares */
  paid_price_eur: number | null;
  buy_fx_rate: number | null;
  /** El cambio USD/EUR de la compra no corresponde a una fecha conocida */
  buy_fx_estimated: boolean;
  /** Se pagó con dinero nuevo: cuenta como aportación */
  new_money: boolean;
  gross: CryptoFigures;
  net: CryptoFigures;
}

/** Cuánto ha cambiado el valor de las compras actuales: en 24 h las criptomonedas y desde previous_day las skins. */
export interface DayChange {
  eur: number;
  pct: number;
  /** Compras de criptomonedas incluidas */
  cryptos: number;
  /** Compras de skins incluidas */
  skins: number;
  /** Compras sin precio con el que comparar, no incluidas */
  missing: number;
}

export interface EditarAportacion {
  /** 'deposit': entra; 'withdrawal': sale */
  kind: 'deposit' | 'withdrawal';
  /** Día en que se movió */
  day?: string | null;
  /** Cantidad, en symbol */
  amount: number;
  /** 'EUR' o la criptomoneda que se movió */
  symbol?: string;
  /** Precio unitario ese día, en price_currency */
  price?: number;
  price_currency?: 'EUR' | 'USD';
  /** De dónde viene o adónde va */
  counterparty: Counterparty;
  /** Cuenta en la que entra o de la que sale */
  location?: string | null;
  note?: string | null;
  /** version del registro en GET /api/inversiones */
  version: string;
}

/**
 * Esquema de entrada para actualizar una posición existente.
 * Un campo opcional ausente se conserva; enviado como null, se borra.
 */
export interface EditarInversion {
  /** version del registro en GET /api/inversiones */
  version: string;
  /** Cantidad que queda, sin lo vendido */
  amount: number;
  /** Precio unitario de compra (USD para crypto, EUR para skins) */
  buy_price: number;
  /** Ticker de la moneda (ej: 'BTC', 'ETH') */
  symbol?: string | null;
  /** Identificador CoinGecko (ej: 'bitcoin') */
  coin_id?: string | null;
  /** Nombre de mercado de Steam del item */
  market_hash_name?: string | null;
  /** Exterior/desgaste (ej: 'Field-Tested') */
  wear?: string | null;
  /** Float del arma (opcional) */
  float_value?: number | null;
  /** Fecha de compra */
  buy_date?: string | null;
  /** Comisión de compra de lo que queda, en EUR */
  fee_eur?: number | null;
  /** Crypto pagada con dinero nuevo. Se conserva si se omite */
  new_money?: boolean | null;
  /** Guardar aunque cambie el beneficio de las ventas de la compra */
  confirm_sales_change?: boolean;
}

export interface EditarSaldoEstable {
  symbol: StablecoinSymbol;
  /** Cantidad de monedas */
  amount: number;
  /** Dónde está guardada (ej: 'KuCoin') */
  location?: string | null;
  /** Lo que aumenta o disminuye el saldo es dinero que entra en la cuenta o sale de ella: se apunta como tal */
  external?: boolean;
  /** version del registro en GET /api/inversiones */
  version: string;
}

export type EntryType = 'crypto' | 'skin' | 'cash';

/** Noticia que puede afectar a la cartera; el resto de sus datos están en items. */
export interface FeaturedNews {
  item_id: string;
  level: 'destacada' | 'secundaria';
  score: number;
  event: string;
  reasons: string[];
}

export interface FechaCompra {
  id: string;
  /** version del registro en GET /api/inversiones */
  version: string;
  buy_date: string;
}

/** Fechas de compra de varias posiciones de cripto a la vez. */
export interface FechasCompra {
  fechas: FechaCompra[];
  /** Guardar aunque cambie el beneficio de las ventas de la compra */
  confirm_sales_change?: boolean;
}

export interface Figures {
  /** Sin cotización, el coste */
  value_eur: number;
  pnl_eur: number;
  pnl_percentage: number;
  /** Precio unitario; 0 sin cotización */
  price_eur: number;
}

export interface FlowChanged {
  message: string;
  id: string;
}

export interface FlowSaved {
  message: string;
  id: string;
  /** Algo que revisar, aunque se haya guardado. Ya está dentro de message */
  warning: string | null;
}

export interface Health {
  status: 'ok';
}

export interface Message {
  message: string;
}

export interface MoverFigures {
  price_eur: number;
  /** Lo que ha cambiado en el período el valor de las unidades actuales */
  change_eur: number;
  pnl_eur: number;
  pnl_percentage: number;
}

export type NewsCategory = 'cripto' | 'economia' | 'bolsa' | 'cs2';

export interface NewsItem {
  id: string;
  source: string;
  category: NewsCategory;
  title: string;
  url: string;
  lang: string;
  published_at: string;
}

export interface NewsResponse {
  /** El servidor está descargando noticias en segundo plano */
  refreshing: boolean;
  updated_at: string | null;
  featured: FeaturedNews[];
  items: NewsItem[];
  sources: NewsSource[];
}

export interface NewsSource {
  id: string;
  name: string;
  category: NewsCategory;
  official: boolean;
  /** quiet: responde, pero sin noticias recientes; empty: responde sin ninguna noticia */
  status: 'pending' | 'down' | 'empty' | 'ok' | 'quiet';
  count: number;
  last_success_at: string | null;
  /** Hasta entonces no admite otra descarga; null si ya la admite */
  retry_at: string | null;
}

/** Precio objetivo de un activo de la cartera. */
export interface NuevaAlerta {
  asset_type: 'crypto' | 'skin';
  /** Clave del activo en GET /api/alertas */
  asset_key: string;
  /** Precio unitario en EUR */
  target_eur: number;
}

/** Esquema de entrada para registrar una nueva posición de Crypto o CS2 Skin. */
export interface NuevaInversion {
  /** Tipo de activo: 'crypto' o 'skin' */
  tipo: 'crypto' | 'skin';
  /** Identificador para la API (ej: 'bitcoin', 'ethereum') */
  coin_id?: string | null;
  /** Ticker de la moneda (ej: 'BTC', 'ETH') */
  symbol?: string | null;
  /** Moneda de buy_price en crypto */
  buy_currency?: 'USD' | 'EUR';
  /** Nombre de mercado de Steam del item */
  market_hash_name?: string | null;
  /** Exterior/desgaste (ej: 'Field-Tested') */
  wear?: string | null;
  /** Float del arma (opcional) */
  float_value?: number | null;
  /** Cantidad adquirida */
  amount: number;
  /** Precio unitario (buy_currency en crypto, EUR en skins) */
  buy_price: number;
  /** Fecha de compra */
  buy_date?: string | null;
  /** Comisión total de la compra en EUR */
  fee_eur?: number;
  /** Crypto pagada con dinero nuevo y no con saldo de la cuenta: cuenta como aportación */
  new_money?: boolean;
  /** Saldo con el que se pagó la crypto: se le resta en la misma operación */
  balance?: AjusteSaldo | null;
  /** Dónde queda la crypto (ej: 'KuCoin') */
  location?: string | null;
}

/** Monedas que pasan de una cuenta propia a otra. Lo que sale y no llega es la comisión. */
export interface NuevoTraspaso {
  /** 'cash': una moneda estable */
  asset_type: 'crypto' | 'cash';
  /** asset_key de la criptomoneda o símbolo de la estable */
  asset_key: string;
  sent: number;
  received: number;
  /** null: no se sabía dónde estaba */
  origin?: string | null;
  destination: string;
  /** Hoy si se omite */
  day?: string | null;
}

export interface OutsideBackup {
  /** Hay una carpeta en BACKUP_COPY_DIR */
  enabled: boolean;
  /** Última copia que ha llegado allí; null si ninguna desde que arrancó la app */
  last_at: string | null;
  /** La más reciente no ha podido llegar */
  failed: boolean;
}

export interface Overview {
  total: Totals;
  /** Con las monedas estables */
  crypto: SummaryGroup;
  skins: SummaryGroup;
  /** Criptomonedas sin las monedas estables */
  coins: Totals;
  /** Valor de las skins a precio de Steam */
  steam_value_eur: number;
  /** null si no hay con qué comparar */
  day_change: DayChange | null;
  allocation: AllocationSlice[];
}

export interface PeriodMovers {
  crypto: PriceMovers;
  skins: PriceMovers;
}

/** Exchange o monedero y lo que hay en él. */
export interface Place {
  /** null: lo que no se ha indicado dónde está */
  name: string | null;
  coins: PlacedCoin[];
  stablecoins: PlacedStablecoin[];
  /** Con las monedas estables */
  gross: PlaceValue;
  net: PlaceValue;
}

export interface PlaceValue {
  value_eur: number;
}

/** La parte de una criptomoneda que hay en un lugar. */
export interface PlacedCoin {
  asset_key: string;
  asset_name: string;
  amount: number;
  total_invested_eur: number;
  gross: Result;
  net: Result;
}

export interface PlacedStablecoin {
  symbol: StablecoinSymbol;
  amount: number;
  value_eur: number;
}

export interface PortfolioResponse {
  api_version: number;
  /** El servidor está consultando cotizaciones en segundo plano */
  refreshing: boolean;
  cryptos: CryptoInvestment[];
  skins: SkinInvestment[];
  stablecoins: StablecoinBalance[];
  assets: Asset[];
  /** De más a menos valor y, al final, lo que está sin ubicar */
  places: Place[];
  /** Todos los lugares usados alguna vez, en orden de aparición */
  known_places: string[];
  summary: Summary;
  real_return: RealReturnModes;
  price_movers: Partial<Record<ChangePeriod, PeriodMovers>>;
  /** Variación de precio a partir de la que una skin cuenta como movimiento */
  min_skin_change_eur: number;
  realized_trades: RealizedTrade[];
  trash: TrashedPurchase[];
  usd_eur_rate: number;
  /** No se conoce ningún cambio real y se usa uno fijo */
  usd_eur_rate_estimated: boolean;
  /** Día (UTC) con el que se comparan hoy las skins; null sin histórico */
  previous_day: string | null;
  /** Primer día (UTC) con precios de skins guardados */
  history_since: string | null;
  last_backup_at: string | null;
  outside_backup: OutsideBackup;
}

/** Valor bruto de la cartera al final de un día. */
export interface PortfolioSnapshot {
  id: number;
  date: string;
  total_value_eur: number;
  min_value_eur: number;
  max_value_eur: number;
  total_invested_eur: number;
  pnl_eur: number;
  pnl_percentage: number;
  crypto_value_eur: number;
  skins_value_eur: number;
  realized_pnl_eur: number;
}

/** Alerta activa. Desaparece al saltar y queda como aviso. */
export interface PriceAlert {
  id: number;
  asset_type: AssetType;
  asset_key: string;
  asset_name: string;
  direction: 'up' | 'down';
  target_eur: number;
  /** null si el activo ya no está en la cartera */
  price_eur: number | null;
}

/** Variación del precio de mercado en un período, en %. */
export interface PriceChange {
  pct: number;
  /** La de Steam, para contrastar la de otro mercado de skins */
  steam_pct: number | null;
}

export interface PriceHistoryResponse {
  /** Día (UTC), precio en euros y precio sin la comisión de venta; del más antiguo al más reciente */
  points: [string, number, number][];
  /** 'app' son los guardados por la aplicación */
  sources: PriceHistorySource[];
}

export type PriceHistorySource = 'binance' | 'kucoin' | 'coingecko' | 'csfloat' | 'app';

export interface PriceMover {
  asset_key: string;
  asset_name: string;
  pct: number;
  /** Variación en Steam cuando va en sentido contrario: puede que solo haya cambiado la oferta más baja */
  opposing_steam_pct: number | null;
  gross: MoverFigures;
  net: MoverFigures;
}

export interface PriceMovers {
  up: PriceMover[];
  down: PriceMover[];
  /** false: aún no hay histórico del período; true sin movimientos: no ha cambiado nada */
  has_data: boolean;
}

export interface PurchaseChanged {
  message: string;
  id: string;
  tipo: AssetType;
}

export interface PurchaseSaved {
  message: string;
  id: string;
  tipo: AssetType;
  /** Algo que revisar, aunque se haya guardado. Ya está dentro de message */
  warning: string | null;
}

/** Resultado del dinero puesto: lo que vale más lo que salió, menos lo que entró. */
export interface RealReturn {
  contributed_eur: number;
  withdrawn_eur: number;
  net_contributed_eur: number;
  /** Parte de lo aportado sin origen conocido */
  unknown_in_eur: number;
  /** Parte de lo retirado sin destino conocido */
  unknown_out_eur: number;
  value_eur: number;
  result_eur: number;
  /** Sobre todo lo aportado */
  result_percentage: number;
  /** Si lo que salió sin destino conocido se hubiera perdido */
  worst_case_eur: number;
  /** Parte del resultado que no explican las compras y ventas registradas */
  unreconciled_eur: number;
  /** Rentabilidad anual (XIRR), en % */
  annual_pct: number | null;
  /** Por qué no hay rentabilidad anual: falta alguna fecha, no ha pasado un año o no tiene una única solución */
  annual_missing: 'undated' | 'short' | 'undefined' | null;
}

export interface RealReturnModes {
  gross: RealReturns;
  net: RealReturns;
}

/** null: no consta de dónde salió el dinero de alguna criptomoneda. */
export interface RealReturns {
  total: RealReturn | null;
  /** Con las monedas estables */
  crypto: RealReturn | null;
  skins: RealReturn;
}

export interface RealizedTrade {
  id: string;
  asset_type: AssetType;
  asset_name: string;
  detail: string | null;
  amount_sold: number;
  buy_price_eur: number;
  sell_price_eur: number;
  /** Precio por unidades, sin descontar comisiones */
  received_eur: number;
  pnl_eur: number;
  pnl_percentage: number;
  buy_date: string | null;
  fees_eur: number;
  sold_at: string | null;
}

/** Esquema de entrada para registrar una venta parcial o total. */
export interface RegistrarVenta {
  /** version del registro en GET /api/inversiones */
  version: string;
  /** Cantidad a vender */
  amount_sold: number;
  /** Precio unitario de venta (USD para crypto, EUR para skins) */
  sell_price: number;
  /** Fecha de la venta (hoy si se omite) */
  sold_on?: string | null;
  /** Comisión de la venta en EUR */
  fee_eur?: number;
  /** Crypto cobrada en el banco y no como saldo de la cuenta: cuenta como retirada */
  to_bank?: boolean;
  /** Saldo en el que se cobró la crypto, ya existente o nuevo: se le suma en la misma operación */
  balance?: AjusteSaldo | SaldoNuevo | null;
  /** De dónde sale la crypto vendida; null si no se indica */
  location?: string | null;
}

/** Lo que vale algo y lo que se gana con ello. */
export interface Result {
  /** Sin cotización, el coste */
  value_eur: number;
  pnl_eur: number;
  pnl_percentage: number;
}

/** Esquema de entrada para crear o actualizar el saldo de una moneda estable. */
export interface SaldoEstable {
  symbol: StablecoinSymbol;
  /** Cantidad de monedas */
  amount: number;
  /** Dónde está guardada (ej: 'KuCoin') */
  location?: string | null;
  /** Lo que aumenta o disminuye el saldo es dinero que entra en la cuenta o sale de ella: se apunta como tal */
  external?: boolean;
}

export interface SaldoNuevo {
  symbol: StablecoinSymbol;
  /** Cantidad de monedas */
  amount: number;
  /** Dónde está guardada (ej: 'KuCoin') */
  location?: string | null;
}

export interface SaleDeleted {
  status: 'deleted';
  id: string;
}

export interface SaleSaved {
  message: string;
  warning: string | null;
  trade_id: string;
  pnl_eur: number;
  pnl_percentage: number;
  remaining_amount: number;
}

/** Rechazo (409): la corrección cambia el beneficio de ventas ya registradas y hay que confirmarla. */
export interface SalesChange {
  detail: string;
  code: 'confirm_sales_change';
  sales: number;
  pnl_before_eur: number;
  pnl_after_eur: number;
}

export interface SkinInvestment {
  id: string;
  /** Se devuelve al modificarla: si ya no es la actual, el servidor lo rechaza (409) */
  version: string;
  /** Identifica el activo: es la misma en todas sus compras */
  asset_key: string;
  asset_name: string;
  /** Precio unitario, sin comisiones */
  buy_price_eur: number;
  buy_date: string | null;
  fee_eur: number;
  /** Lo que cuestan además del precio: fee_eur y las unidades perdidas en traspasos */
  added_cost_eur: number;
  prices_updated_at: string | null;
  /** El precio es antiguo porque no se ha podido actualizar */
  price_stale: boolean;
  /** Precio con el que se compara hoy, o el de compra si es posterior; null si no se conoce */
  previous_price_eur: number | null;
  price_changes: Partial<Record<ChangePeriod, PriceChange>>;
  /** Coste, con comisiones */
  total_invested_eur: number;
  market_hash_name: string;
  wear: string | null;
  float_value: number | null;
  amount: number;
  precio_csfloat: number | null;
  precio_steam: number | null;
  precio_skinport: number | null;
  external_prices: Record<string, number>;
  /** De dónde sale el precio que la valora */
  price_source: SkinPriceSource;
  gross: Figures;
  net: Figures;
}

export type SkinPriceSource = 'csfloat' | 'steam' | 'external' | 'none';

export interface StablecoinBalance {
  id: number;
  version: string;
  symbol: StablecoinSymbol;
  amount: number;
  /** Exchange o monedero donde está */
  location: string | null;
  price_eur: number;
  value_eur: number;
}

export type StablecoinSymbol = 'USDT' | 'USDC' | 'DAI' | 'FDUSD' | 'PYUSD' | 'EURC' | 'EURI';

export interface Summary {
  gross: Overview;
  net: Overview;
  realized_pnl_eur: number;
  stablecoins_eur: number;
}

export interface SummaryBreakdown {
  crypto: SummaryGroup;
  skins: SummaryGroup;
}

export interface SummaryGroup {
  total_value_eur: number;
  total_invested_eur: number;
  pnl_eur: number;
  pnl_percentage: number;
  /** Parte del valor de la cartera */
  allocation_percentage: number;
}

export interface SummaryResponse {
  total_value_eur: number;
  total_invested_eur: number;
  total_pnl_eur: number;
  total_pnl_percentage: number;
  total_realized_pnl_eur: number;
  usd_eur_rate: number;
  breakdown: SummaryBreakdown;
}

export interface Totals {
  total_value_eur: number;
  total_invested_eur: number;
  pnl_eur: number;
  pnl_percentage: number;
}

export interface Transfer {
  id: string;
  asset_type: 'crypto' | 'cash';
  symbol: string;
  day: string;
  sent: number;
  received: number;
  /** Lo que no llegó */
  fee: number;
  /** Al precio actual; null sin cotización */
  fee_eur: number | null;
  /** null: no se sabía dónde estaba */
  origin: string | null;
  destination: string;
}

export interface TransferChanged {
  message: string;
  id: string;
}

export interface TransfersResponse {
  transfers: Transfer[];
}

export interface TrashChanged {
  message: string;
  id: string;
  tipo: EntryType;
}

/** Compra, aportación o retirada eliminada que todavía se puede restaurar. */
export interface TrashedPurchase {
  id: string;
  asset_type: EntryType;
  asset_name: string;
  amount: number;
  buy_price_eur: number;
  buy_date: string | null;
  deleted_at: string;
  /** Cuándo se eliminará sola definitivamente */
  purge_at: string;
}
