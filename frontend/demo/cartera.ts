/**
 * Los cálculos del servidor, en el navegador y con una cartera inventada. Es solo para la demo de un archivo, que no tiene
 * servidor detrás: la aplicación real los hace en `dominio/` y `services/`, con decimales exactos. `cartera.test.ts`
 * comprueba que los dos dan las mismas cifras.
 */
import type {
  Asset,
  CashFlow,
  ContributionsResponse,
  CryptoInvestment,
  Overview,
  Place,
  PlacedCoin,
  PortfolioResponse,
  PriceChange,
  PriceMover,
  PriceMovers,
  RealizedTrade,
  RealReturn,
  RealReturns,
  SkinInvestment,
  StablecoinBalance,
  StablecoinSymbol,
  Totals,
  Transfer,
  TrashedPurchase,
} from '../src/types/api';

export type Mode = 'gross' | 'net';
const MODES = ['gross', 'net'] as const;
export const NET: Record<string, number> = { crypto: 0.998, csfloat: 0.98 };
const EURO_COINS = ['EURC', 'EURI'];
const TRASH_DAYS = 30;

/** Precio inventado de un activo, aunque no esté en la cartera. */
export interface Quote {
  type: 'crypto' | 'skin';
  key: string;
  /** Símbolo o nombre de mercado, con su desgaste. */
  name: string;
  priceEur: number;
  previousEur: number;
  steamEur: number | null;
  changes: Partial<Record<'1d' | '7d' | '30d', PriceChange>>;
}

interface Trade {
  id: string;
  /** Orden en que se guardó. */
  at: number;
  amount: number;
  /** En USD las criptomonedas y en EUR las skins. */
  price: number;
  fee: number;
  day: string;
  toBank: boolean;
  place: string | null;
}

export interface Lot {
  id: string;
  at: number;
  type: 'crypto' | 'skin';
  key: string;
  /** Lo comprado, sin descontar lo vendido. */
  amount: number;
  price: number;
  currency: 'USD' | 'EUR';
  fee: number;
  day: string | null;
  newMoney: boolean;
  place: string | null;
  wear: string | null;
  float: number | null;
  marketName: string | null;
  sales: Trade[];
  /** Unidades que se llevó la comisión de un traspaso. */
  lost: { transfer: string; at: number; amount: number }[];
  deletedAt: string | null;
}

export interface Move {
  id: string;
  at: number;
  type: 'crypto' | 'cash';
  key: string;
  day: string;
  sent: number;
  received: number;
  origin: string | null;
  destination: string;
}

export interface Flow extends Omit<CashFlow, 'version' | 'value_eur' | 'imported'> {
  at: number;
  deletedAt: string | null;
}

export interface Balance {
  id: number;
  symbol: StablecoinSymbol;
  amount: number;
  location: string | null;
}

export interface Portfolio {
  fx: number;
  quotes: Quote[];
  lots: Lot[];
  moves: Move[];
  flows: Flow[];
  balances: Balance[];
}

/** Sin el ruido de los decimales de JavaScript. */
export const clean = (n: number) => Number(n.toPrecision(14));
const sum = (numbers: number[]) => numbers.reduce((total, n) => total + n, 0);
export const percentage = (part: number, whole: number) => (whole > 0 ? (part / whole) * 100 : 0);
const pad = (n: number) => String(n).padStart(2, '0');
export const today = () => {
  const now = new Date();
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
};
export const quoteOf = (p: Portfolio, type: string, key: string) =>
  p.quotes.find((q) => q.type === type && q.key === key)!;
export const samePlace = (a: string | null, b: string | null) => (a ?? '').toLowerCase() === (b ?? '').toLowerCase();

// ---------------------------------------------------------------- compras

interface Sold extends Trade {
  buyFee: number;
  carried: number;
}

/** Lo que queda de una compra y lo que le corresponde a cada venta. */
export function resolve(lot: Lot) {
  let amount = lot.amount;
  let carried = 0;
  let fee = lot.fee;
  const sales: Sold[] = [];
  const spent = [...lot.sales.map((sale) => ({ sale, ...sale })), ...lot.lost.map((l) => ({ sale: null, ...l }))];
  for (const { sale, amount: units } of spent.sort((a, b) => a.at - b.at)) {
    const part = units / amount;
    amount = clean(amount - units);
    if (!sale) {
      carried += units;
      continue;
    }
    sales.push({ ...sale, buyFee: fee * part, carried: carried * part });
    fee -= fee * part;
    carried -= carried * part;
  }
  return { amount, fee, carried, sales };
}

export const unitCost = (lot: Lot, fx: number) => (lot.currency === 'USD' ? lot.price * fx : lot.price);
const sellPrice = (lot: Lot, sale: Trade, fx: number) => (lot.type === 'crypto' ? sale.price * fx : sale.price);

export function saleResult(lot: Lot, sale: Sold, fx: number) {
  const cost = unitCost(lot, fx);
  const fees = sale.buyFee + cost * sale.carried;
  const invested = cost * sale.amount + fees;
  const received = sellPrice(lot, sale, fx) * sale.amount;
  const pnl = received - sale.fee - invested;
  return { received, fees: fees + sale.fee, pnl, pct: percentage(pnl, invested) };
}

export const standing = (p: Portfolio) => p.lots.filter((lot) => !lot.deletedAt);

function position(p: Portfolio, lot: Lot): CryptoInvestment | SkinInvestment {
  const quote = quoteOf(p, lot.type, lot.key);
  const { amount, fee, carried } = resolve(lot);
  const cost = unitCost(lot, p.fx);
  const added = fee + cost * carried;
  const invested = cost * amount + added;
  const market = lot.type === 'crypto' ? 'crypto' : 'csfloat';
  const isNew = !!lot.day && (lot.type === 'crypto' ? lot.day >= today() : lot.day > yesterday());
  const figures = (rate: number) => ({
    price_eur: quote.priceEur * rate,
    value_eur: quote.priceEur * rate * amount,
    pnl_eur: quote.priceEur * rate * amount - invested,
    pnl_percentage: percentage(quote.priceEur * rate * amount - invested, invested),
  });
  const common = {
    id: lot.id,
    version: 'demo',
    asset_key: lot.key,
    asset_name: quote.name,
    amount,
    buy_price_eur: cost,
    buy_date: lot.day,
    fee_eur: fee,
    added_cost_eur: added,
    total_invested_eur: invested,
    prices_updated_at: new Date().toISOString(),
    price_stale: false,
    previous_price_eur: isNew ? cost : quote.previousEur,
    price_changes: quote.changes,
  };
  if (lot.type === 'skin') {
    return {
      ...common,
      market_hash_name: lot.marketName!,
      wear: lot.wear,
      float_value: lot.float,
      precio_csfloat: quote.priceEur,
      precio_steam: quote.steamEur,
      precio_skinport: null,
      external_prices: {},
      price_source: 'csfloat',
      gross: figures(1),
      net: figures(NET[market]),
    };
  }
  const inUsd = (rate: number) => ({ ...figures(rate), price_usd: (quote.priceEur * rate) / p.fx });
  return {
    ...common,
    coin_id: lot.key,
    coingecko_id: lot.key,
    symbol: quote.name,
    buy_price: cost / p.fx,
    paid_price_eur: lot.currency === 'EUR' ? lot.price : null,
    buy_fx_rate: p.fx,
    buy_fx_estimated: !lot.day,
    new_money: lot.newMoney,
    gross: inUsd(1),
    net: inUsd(NET.crypto),
  };
}

const yesterday = () => new Date(Date.now() - 864e5).toISOString().slice(0, 10);

// ---------------------------------------------------------------- lugares

/** Cuánto hay en cada lugar de una moneda: compras, ventas y traspasos, en el orden en que se guardaron. */
export function balancesOf(p: Portfolio, key: string): Map<string | null, number> {
  const lots = standing(p).filter((lot) => lot.type === 'crypto' && lot.key === key);
  const found = new Map<string | null, number>();
  const add = (place: string | null, amount: number) => {
    if (amount > 0) found.set(place, clean((found.get(place) ?? 0) + amount));
  };
  const take = (place: string | null, amount: number) => {
    let missing = amount;
    const rank = (name: string | null) => (name === place ? 0 : name === null ? 1 : 2);
    for (const name of [...found.keys()].sort((a, b) => rank(a) - rank(b) || found.get(b)! - found.get(a)!)) {
      const taken = Math.min(found.get(name)!, missing);
      missing = clean(missing - taken);
      const left = clean(found.get(name)! - taken);
      if (left > 0) found.set(name, left);
      else found.delete(name);
      if (missing <= 0) break;
    }
    return amount - missing;
  };
  const events = [
    ...lots.map((lot) => ({ at: lot.at, run: () => add(lot.place, lot.amount) })),
    ...lots.flatMap((lot) => lot.sales.map((s) => ({ at: s.at, run: () => void take(s.place, s.amount) }))),
    ...p.moves
      .filter((m) => m.type === 'crypto' && m.key === key)
      .map((m) => ({ at: m.at, run: () => add(m.destination, clean(take(m.origin, m.sent) - (m.sent - m.received))) })),
  ];
  for (const event of events.sort((a, b) => a.at - b.at)) event.run();
  const held = sum(lots.map((lot) => resolve(lot).amount));
  const difference = clean(held - sum([...found.values()]));
  if (difference > 1e-9) add(null, difference);
  else if (difference < -1e-9) take(null, -difference);
  return found;
}

/** Los lugares con nombre, en el orden en que aparecieron. */
export function knownPlaces(p: Portfolio): string[] {
  const seen = [
    ...standing(p).map((lot) => ({ at: lot.at, name: lot.place })),
    ...p.moves.map((m) => ({ at: m.at, name: m.destination as string | null })),
  ].sort((a, b) => a.at - b.at);
  const found = new Map<string, string>();
  for (const name of [...seen.map((s) => s.name), ...p.balances.map((b) => b.location)]) {
    if (name && !found.has(name.toLowerCase())) found.set(name.toLowerCase(), name);
  }
  return [...found.values()];
}

/** El nombre de un lugar como está escrito ya, si lo está. */
export const spelled = (p: Portfolio, name: string | null | undefined) =>
  name ? (knownPlaces(p).find((known) => samePlace(known, name)) ?? name) : null;

function buildPlaces(p: Portfolio, assets: Asset[], stablecoins: StablecoinBalance[]): Place[] {
  const found = new Map<string | null, Omit<Place, Mode>>();
  const at = (name: string | null) => {
    const known = spelled(p, name);
    if (!found.has(known)) found.set(known, { name: known, coins: [], stablecoins: [] });
    return found.get(known)!;
  };
  for (const asset of assets.filter((a) => a.asset_type === 'crypto')) {
    for (const [name, amount] of balancesOf(p, asset.asset_key)) {
      const share = amount / asset.amount;
      const invested = asset.total_invested_eur * share;
      const part = (mode: Mode) => {
        const value = asset[mode].value_eur * share;
        return { value_eur: value, pnl_eur: value - invested, pnl_percentage: percentage(value - invested, invested) };
      };
      const { asset_key, asset_name } = asset;
      const coin: PlacedCoin = { asset_key, asset_name, amount, total_invested_eur: invested, gross: part('gross'), net: part('net') };
      at(name).coins.push(coin);
    }
  }
  for (const { symbol, amount, value_eur, location } of stablecoins) {
    const here = at(location).stablecoins;
    const same = here.find((c) => c.symbol === symbol);
    if (same) Object.assign(same, { amount: clean(same.amount + amount), value_eur: same.value_eur + value_eur });
    else here.push({ symbol, amount, value_eur });
  }
  const places = [...found.values()].map((place): Place => {
    const value = (mode: Mode) => ({
      value_eur: sum([...place.coins.map((c) => c[mode].value_eur), ...place.stablecoins.map((c) => c.value_eur)]),
    });
    place.coins.sort((a, b) => b.gross.value_eur - a.gross.value_eur);
    place.stablecoins.sort((a, b) => b.value_eur - a.value_eur);
    return { ...place, gross: value('gross'), net: value('net') };
  });
  return places.sort((a, b) => Number(a.name === null) - Number(b.name === null) || b.gross.value_eur - a.gross.value_eur);
}

export const transfersOf = (p: Portfolio): Transfer[] =>
  [...p.moves]
    .sort((a, b) => b.day.localeCompare(a.day) || b.at - a.at)
    .map((m) => {
      const fee = clean(m.sent - m.received);
      const price = m.type === 'crypto' ? quoteOf(p, 'crypto', m.key).priceEur : coinPrice(p, m.key);
      const symbol = m.type === 'crypto' ? quoteOf(p, 'crypto', m.key).name : m.key;
      const { id, day, sent, received, origin, destination } = m;
      return { id, asset_type: m.type, symbol, day, sent, received, fee, fee_eur: fee * price, origin, destination };
    });

// ---------------------------------------------------------------- totales

export const coinPrice = (p: Portfolio, symbol: string) => (EURO_COINS.includes(symbol) ? 1 : p.fx);

type Position = CryptoInvestment | SkinInvestment;
const byAsset = <T extends Position>(lots: T[]) => {
  const groups = new Map<string, T[]>();
  for (const lot of lots) groups.set(lot.asset_key, [...(groups.get(lot.asset_key) ?? []), lot]);
  return [...groups.values()];
};
const totals = (invested: number, value: number): Totals => ({
  total_value_eur: value,
  total_invested_eur: invested,
  pnl_eur: value - invested,
  pnl_percentage: percentage(value - invested, invested),
});
const totalsOf = (lots: Position[], mode: Mode) =>
  totals(sum(lots.map((l) => l.total_invested_eur)), sum(lots.map((l) => l[mode].value_eur)));

function buildAsset(lots: Position[]): Asset {
  const [first] = lots;
  const isCoin = 'coin_id' in first;
  const amount = clean(sum(lots.map((l) => l.amount)));
  const average = (price: (lot: Position) => number) => sum(lots.map((l) => l.amount * price(l))) / amount;
  const valued = (mode: Mode) => {
    const { total_value_eur: value, total_invested_eur: invested, pnl_eur, pnl_percentage } = totalsOf(lots, mode);
    const breakEven = invested > 0 ? percentage(invested - value, value) : null;
    return { ...first[mode], value_eur: value, pnl_eur, pnl_percentage, break_even_percentage: breakEven };
  };
  const invested = sum(lots.map((l) => l.total_invested_eur));
  return {
    asset_type: isCoin ? 'crypto' : 'skin',
    asset_key: first.asset_key,
    asset_name: first.asset_name,
    amount,
    buy_price_eur: average((l) => l.buy_price_eur),
    buy_price_usd: isCoin ? average((l) => (l as CryptoInvestment).buy_price) : null,
    average_cost_eur: invested / amount,
    total_invested_eur: invested,
    gross: valued('gross'),
    net: valued('net'),
  };
}

function buildOverview(cryptos: CryptoInvestment[], skins: SkinInvestment[], stables: StablecoinBalance[], mode: Mode): Overview {
  const stable = sum(stables.map((c) => c.value_eur));
  const coins = totalsOf(cryptos, mode);
  const crypto = totals(coins.total_invested_eur + stable, coins.total_value_eur + stable);
  const items = totalsOf(skins, mode);
  const whole = totals(crypto.total_invested_eur + items.total_invested_eur, crypto.total_value_eur + items.total_value_eur);
  const all: Position[] = [...cryptos, ...skins];
  const rate = (lot: Position) => (mode === 'net' ? NET['coin_id' in lot ? 'crypto' : 'csfloat'] : 1);
  const compared = all.filter((l) => l.previous_price_eur !== null);
  const now = sum(compared.map((l) => l[mode].value_eur));
  const before = sum(compared.map((l) => l.previous_price_eur! * rate(l) * l.amount));
  const values = new Map<string, number>();
  for (const [name, value] of [
    ...all.map((l) => [l.asset_name, l[mode].value_eur] as const),
    ...stables.map((c) => [c.symbol, c.value_eur] as const),
  ]) {
    values.set(name, (values.get(name) ?? 0) + value);
  }
  const ranked = [...values].filter(([, value]) => value > 0).sort((a, b) => b[1] - a[1]);
  const rest = sum(ranked.slice(6).map(([, value]) => value));
  const slices: [string | null, number][] = [...ranked.slice(0, 6), ...(rest ? [[null, rest] as [null, number]] : [])];
  return {
    total: whole,
    crypto: { ...crypto, allocation_percentage: percentage(crypto.total_value_eur, whole.total_value_eur) },
    skins: { ...items, allocation_percentage: percentage(items.total_value_eur, whole.total_value_eur) },
    coins,
    steam_value_eur: sum(skins.map((s) => s.precio_steam! * (mode === 'net' ? 1 / 1.15 : 1) * s.amount)),
    day_change:
      before > 0
        ? {
            eur: now - before,
            pct: percentage(now - before, before),
            missing: all.length - compared.length,
            cryptos: cryptos.length,
            skins: skins.length,
          }
        : null,
    allocation: slices.map(([name, value]) => ({
      name,
      value_eur: value,
      percentage: percentage(value, sum(slices.map(([, v]) => v))),
    })),
  };
}

function buildMovers(lots: Position[], period: '1d' | '7d' | '30d'): PriceMovers {
  const groups = byAsset(lots.filter((l) => l.price_changes[period]));
  const movers: PriceMover[] = [];
  for (const group of groups) {
    const [first] = group;
    const { pct, steam_pct } = first.price_changes[period]!;
    const before = 1 + pct / 100;
    const price = first.gross.price_eur;
    const isTiny = !('coin_id' in first) && Number(Math.abs(price - price / before).toFixed(2)) < 0.1;
    if (Math.abs(pct) < 0.005 || isTiny) continue;
    const move = (mode: Mode) => {
      const { total_value_eur: value, pnl_eur, pnl_percentage } = totalsOf(group, mode);
      return { price_eur: first[mode].price_eur, change_eur: value - value / before, pnl_eur, pnl_percentage };
    };
    movers.push({
      asset_key: first.asset_key,
      asset_name: first.asset_name,
      pct,
      opposing_steam_pct: steam_pct !== null && steam_pct * pct < 0 ? steam_pct : null,
      gross: move('gross'),
      net: move('net'),
    });
  }
  movers.sort((a, b) => b.pct - a.pct);
  return {
    up: movers.filter((m) => m.pct > 0).slice(0, 3),
    down: movers.filter((m) => m.pct < 0).reverse().slice(0, 3),
    has_data: groups.length > 0,
  };
}

// ---------------------------------------------------------------- resultado real

interface Crossing {
  day: string | null;
  eur: number;
  known: boolean;
}

export const flowValue = (p: Portfolio, f: Flow) => f.amount * f.price * (f.price_currency === 'USD' ? p.fx : 1);

function crossings(p: Portfolio, type: 'crypto' | 'skin'): Crossing[] {
  return standing(p)
    .filter((lot) => lot.type === type)
    .flatMap((lot) => [
      ...(type === 'skin' || lot.newMoney
        ? [{ day: lot.day, eur: unitCost(lot, p.fx) * lot.amount + lot.fee, known: true }]
        : []),
      ...lot.sales
        .filter((sale) => type === 'skin' || sale.toBank)
        .map((sale) => ({ day: sale.day, eur: sale.fee - sellPrice(lot, sale, p.fx) * sale.amount, known: true })),
    ]);
}

/** XIRR en %, o por qué no se puede calcular. */
function annualRate(moved: Crossing[], value: number): Pick<RealReturn, 'annual_pct' | 'annual_missing'> {
  if (moved.some((c) => !c.day)) return { annual_pct: null, annual_missing: 'undated' };
  const days = (day: string) => Math.round((Date.parse(today()) - Date.parse(day)) / 864e5);
  const flows = [...moved.map((c) => [days(c.day!), -c.eur] as const), [0, value] as const];
  const oldest = Math.max(...flows.map(([d]) => d));
  if (moved.length === 0) return { annual_pct: null, annual_missing: 'undefined' };
  if (oldest < 365) return { annual_pct: null, annual_missing: 'short' };
  const worth = (growth: number) =>
    sum(flows.map(([d, eur]) => eur * Math.exp((growth * (d - (growth > 0 ? oldest : 0))) / 365)));
  const points = Array.from({ length: 806 }, (_, i) => (i - 460) / 50);
  const crossed = points.slice(1).flatMap((high, i) => (worth(points[i]) > 0 !== worth(high) > 0 ? [[points[i], high]] : []));
  if (crossed.length !== 1) return { annual_pct: null, annual_missing: 'undefined' };
  let [low, high] = crossed[0];
  const sign = worth(low) > 0;
  for (let i = 0; i < 60; i++) {
    const middle = (low + high) / 2;
    if (worth(middle) > 0 === sign) low = middle;
    else high = middle;
  }
  return { annual_pct: (Math.exp((low + high) / 2) - 1) * 100, annual_missing: null };
}

function realReturn(moved: Crossing[], value: number, recorded: number): RealReturn {
  const added = (list: Crossing[]) => Math.abs(sum(list.map((c) => c.eur)));
  const entries = moved.filter((c) => c.eur > 0);
  const exits = moved.filter((c) => c.eur < 0);
  const contributed = added(entries);
  const withdrawn = added(exits);
  const unknownOut = added(exits.filter((c) => !c.known));
  const result = value - (contributed - withdrawn);
  return {
    contributed_eur: contributed,
    withdrawn_eur: withdrawn,
    net_contributed_eur: contributed - withdrawn,
    unknown_in_eur: added(entries.filter((c) => !c.known)),
    unknown_out_eur: unknownOut,
    value_eur: value,
    result_eur: result,
    result_percentage: percentage(result, contributed),
    worst_case_eur: result - unknownOut,
    unreconciled_eur: result - recorded,
    ...annualRate(moved, value),
  };
}

function buildReal(p: Portfolio, overview: Overview, trades: RealizedTrade[]): RealReturns {
  const flows = p.flows.filter((f) => !f.deletedAt);
  const crypto: Crossing[] = [
    ...crossings(p, 'crypto'),
    ...flows.map((f) => ({
      day: f.day,
      eur: flowValue(p, f) * (f.kind === 'deposit' ? 1 : -1),
      known: f.counterparty !== 'unknown',
    })),
  ];
  const skins = crossings(p, 'skin');
  const realized = (type: string) => sum(trades.filter((t) => t.asset_type === type).map((t) => t.pnl_eur));
  const isComplete =
    flows.some((f) => f.kind === 'deposit') ||
    (p.balances.length === 0 && standing(p).every((lot) => lot.type === 'skin' || lot.newMoney));
  const gains = [overview.crypto.pnl_eur + realized('crypto'), overview.skins.pnl_eur + realized('skin')];
  const values = [overview.crypto.total_value_eur, overview.skins.total_value_eur];
  return {
    total: isComplete ? realReturn([...crypto, ...skins], sum(values), sum(gains)) : null,
    crypto: isComplete ? realReturn(crypto, values[0], gains[0]) : null,
    skins: realReturn(skins, values[1], gains[1]),
  };
}

export function contributionsOf(p: Portfolio): ContributionsResponse {
  const moved = crossings(p, 'crypto');
  return {
    flows: p.flows
      .filter((f) => !f.deletedAt)
      .sort((a, b) => (b.day ?? '9999').localeCompare(a.day ?? '9999') || b.at - a.at)
      .map((f) => ({ ...f, version: 'demo', value_eur: flowValue(p, f), imported: false })),
    from_purchases_eur: sum(moved.filter((c) => c.eur > 0).map((c) => c.eur)),
    from_sales_eur: -sum(moved.filter((c) => c.eur < 0).map((c) => c.eur)) || 0,
  };
}

// ---------------------------------------------------------------- respuesta

function buildTrades(p: Portfolio): RealizedTrade[] {
  return p.lots
    .flatMap((lot) => resolve(lot).sales.map((sale) => ({ lot, sale })))
    .sort((a, b) => b.sale.day.localeCompare(a.sale.day) || b.sale.at - a.sale.at)
    .map(({ lot, sale }) => {
      const { received, fees, pnl, pct } = saleResult(lot, sale, p.fx);
      return {
        id: sale.id,
        asset_type: lot.type,
        asset_name: quoteOf(p, lot.type, lot.key).name,
        detail: lot.type === 'crypto' ? lot.key : lot.wear,
        amount_sold: sale.amount,
        buy_price_eur: unitCost(lot, p.fx),
        sell_price_eur: sellPrice(lot, sale, p.fx),
        received_eur: received,
        pnl_eur: pnl,
        pnl_percentage: pct,
        buy_date: lot.day,
        fees_eur: fees,
        sold_at: `${sale.day}T12:00:00Z`,
      };
    });
}

const purgeDate = (deletedAt: string) => new Date(Date.parse(deletedAt) + TRASH_DAYS * 864e5).toISOString();

function buildTrash(p: Portfolio): TrashedPurchase[] {
  const entries: TrashedPurchase[] = [
    ...p.lots.map((lot) => ({
      id: lot.id,
      asset_type: lot.type,
      asset_name: quoteOf(p, lot.type, lot.key).name,
      amount: lot.amount,
      buy_price_eur: unitCost(lot, p.fx),
      buy_date: lot.day,
      deleted_at: lot.deletedAt ?? '',
      purge_at: '',
    })),
    ...p.flows.map((f) => ({
      id: f.id,
      asset_type: 'cash' as const,
      asset_name: `${f.kind === 'deposit' ? 'Aportación' : 'Retirada'} en ${f.symbol}`,
      amount: f.amount,
      buy_price_eur: flowValue(p, f) / f.amount,
      buy_date: f.day,
      deleted_at: f.deletedAt ?? '',
      purge_at: '',
    })),
  ];
  return entries
    .filter((entry) => entry.deleted_at)
    .sort((a, b) => b.deleted_at.localeCompare(a.deleted_at))
    .map((entry) => ({ ...entry, purge_at: purgeDate(entry.deleted_at) }));
}

/** Lo mismo que GET /api/inversiones. */
export function portfolioOf(p: Portfolio, historySince: string): PortfolioResponse {
  const held = standing(p)
    .filter((lot) => resolve(lot).amount > 0)
    .map((lot) => position(p, lot));
  const cryptos = held.filter((l): l is CryptoInvestment => 'coin_id' in l);
  const skins = held.filter((l): l is SkinInvestment => !('coin_id' in l));
  const stablecoins = p.balances
    .map((b): StablecoinBalance => {
      const price = coinPrice(p, b.symbol);
      return { ...b, version: 'demo', price_eur: price, value_eur: b.amount * price };
    })
    .sort((a, b) => b.value_eur - a.value_eur);
  const assets = [...byAsset(cryptos), ...byAsset(skins)].map((lots) => buildAsset(lots));
  const trades = buildTrades(p);
  const [gross, net] = MODES.map((mode) => buildOverview(cryptos, skins, stablecoins, mode));
  const movers = (period: '1d' | '7d' | '30d') => ({ crypto: buildMovers(cryptos, period), skins: buildMovers(skins, period) });
  return {
    api_version: 19,
    refreshing: false,
    cryptos,
    skins,
    stablecoins,
    assets,
    places: buildPlaces(p, assets, stablecoins),
    known_places: knownPlaces(p),
    summary: {
      gross,
      net,
      realized_pnl_eur: sum(trades.map((t) => t.pnl_eur)),
      stablecoins_eur: sum(stablecoins.map((c) => c.value_eur)),
    },
    real_return: { gross: buildReal(p, gross, trades), net: buildReal(p, net, trades) },
    price_movers: { '1d': movers('1d'), '7d': movers('7d'), '30d': movers('30d') },
    min_skin_change_eur: 0.1,
    realized_trades: trades,
    trash: buildTrash(p),
    usd_eur_rate: p.fx,
    usd_eur_rate_estimated: false,
    previous_day: yesterday(),
    history_since: historySince,
    last_backup_at: new Date().toISOString(),
    outside_backup: { enabled: false, last_at: null, failed: false },
  };
}
