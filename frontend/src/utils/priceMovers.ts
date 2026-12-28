import type { ChangePeriod, CryptoInvestment, SkinInvestment } from '../types/api';
import type { ValuationMode } from '../types/investments';
import {
  getCryptoValuationPrice,
  getEffectiveSkinPrice,
  getFullSkinName,
  getSkinValuationPrice,
} from './formatters';

/** En skins baratas, unos céntimos son un porcentaje enorme: por debajo de esto no se muestran. */
export const MIN_SKIN_CHANGE_EUR = 0.1;
const TOP = 3;

export type AssetKind = 'crypto' | 'skins';

export interface PriceMover {
  kind: AssetKind;
  assetKey: string;
  name: string;
  price: number;
  /** Variación del precio de mercado en el período. */
  pct: number;
  /** Lo que ha cambiado el valor de las unidades que se tienen ahora. */
  changeEur: number;
  pnlEur: number;
  pnlPct: number;
  /** Variación en Steam, solo si va en sentido contrario a la del mercado que valora la skin. */
  opposingSteamPct: number | null;
}

export interface PriceMovers {
  up: PriceMover[];
  down: PriceMover[];
  /** False si ningún activo tiene precio de referencia para el período. */
  hasData: boolean;
}

/** Lo común a una posición de cualquier tipo. */
interface Lot {
  assetKey: string;
  name: string;
  amount: number;
  marketPrice: number;
  /** Precio según el modo de valoración, bruto o neto. */
  price: number;
  investedEur: number;
  changes: CryptoInvestment['price_changes'];
}

function getMovers(
  kind: AssetKind,
  lots: Lot[],
  period: ChangePeriod,
  minChangeEur: number
): PriceMovers {
  const assets = new Map<string, Lot[]>();
  for (const lot of lots) {
    if (lot.marketPrice > 0 && lot.changes[period]) {
      assets.set(lot.name, [...(assets.get(lot.name) ?? []), lot]);
    }
  }

  const movers: PriceMover[] = [];
  for (const [name, group] of assets) {
    const { assetKey, marketPrice, price, changes } = group[0];
    const { pct, steam_pct: steamPct } = changes[period]!;
    const before = 1 + pct / 100;
    const unitChange = marketPrice - marketPrice / before;
    // Se compara en céntimos, como se muestran los precios
    if (Math.round(Math.abs(unitChange) * 100) < Math.round(minChangeEur * 100)) continue;
    if (Math.abs(pct) < 0.005) continue; // se vería como 0,00 %

    const valueEur = group.reduce((sum, lot) => sum + lot.price * lot.amount, 0);
    const investedEur = group.reduce((sum, lot) => sum + lot.investedEur, 0);
    const pnlEur = valueEur - investedEur;
    movers.push({
      kind,
      assetKey,
      name,
      price,
      pct,
      changeEur: valueEur - valueEur / before,
      pnlEur,
      pnlPct: investedEur > 0 ? (pnlEur / investedEur) * 100 : 0,
      opposingSteamPct: steamPct !== null && steamPct * pct < 0 ? steamPct : null,
    });
  }

  movers.sort((a, b) => b.pct - a.pct);
  return {
    up: movers.filter((m) => m.pct > 0).slice(0, TOP),
    down: movers.filter((m) => m.pct < 0).slice(-TOP).reverse(),
    hasData: assets.size > 0,
  };
}

export function getCryptoMovers(
  cryptos: CryptoInvestment[],
  period: ChangePeriod,
  mode: ValuationMode
): PriceMovers {
  const lots = cryptos.map((c) => ({
    assetKey: c.asset_key,
    name: c.symbol.trim().toUpperCase(),
    amount: c.amount,
    marketPrice: c.current_price_eur,
    price: getCryptoValuationPrice(c.current_price_eur, mode),
    investedEur: c.total_invested_eur,
    changes: c.price_changes,
  }));
  return getMovers('crypto', lots, period, 0);
}

export function getSkinMovers(
  skins: SkinInvestment[],
  period: ChangePeriod,
  mode: ValuationMode
): PriceMovers {
  const lots = skins.map((s) => ({
    assetKey: s.asset_key,
    name: getFullSkinName(s),
    amount: s.amount,
    marketPrice: getEffectiveSkinPrice(s),
    price: getSkinValuationPrice(s, mode),
    investedEur: s.total_invested_eur,
    changes: s.price_changes,
  }));
  return getMovers('skins', lots, period, MIN_SKIN_CHANGE_EUR);
}
