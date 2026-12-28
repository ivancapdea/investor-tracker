import type { CryptoInvestment, SkinInvestment } from '../../types/api';
import type { ValuationMode } from '../../types/investments';
import {
  applySkinFee,
  formatAmount,
  getCryptoValuationPrice,
  getCryptoValue,
  getEffectiveSkinPrice,
  getSkinValuationPrice,
  getSkinValue,
} from '../../utils/formatters';
import type { AssetRef } from '../../utils/useRoute';

/** Una compra, con su valor según el modo de valoración. */
export interface AssetLot<Item> {
  item: Item;
  buyPriceEur: number;
  valueEur: number;
  /** null si no costó nada. */
  pnlPct: number | null;
}

/** Lo que muestra la ficha, igual para criptomonedas y skins. */
export interface AssetDetail<Item> {
  ref: AssetRef;
  name: string;
  subtitle: string;
  /** Caja, cápsula o paquete: usa otro icono. */
  isContainer: boolean;
  /** De la compra más reciente a la más antigua; al final, las que no tienen fecha. */
  lots: AssetLot<Item>[];
  amount: number;
  investedEur: number;
  valueEur: number;
  /** Precio de mercado y precio según el modo de valoración; 0 si no hay cotización. */
  marketPriceEur: number;
  priceEur: number;
  /** Lo que queda de cada euro del histórico de precios según el modo de valoración. */
  historyFactor: number;
  change: CryptoInvestment['price_changes']['1d'];
}

type Item = CryptoInvestment | SkinInvestment;

/** Tipo de artículo cuando no es un arma con desgaste. */
export function containerKind(name: string): string | null {
  if (/capsule\b|autograph$/i.test(name)) return 'Cápsula';
  if (/package$/i.test(name)) return 'Paquete';
  if (/case$/i.test(name)) return 'Caja';
  return null;
}

/** Desgaste y float, o el tipo de artículo: 'Factory New · Float 0,0123'. */
export function describeSkins(skins: SkinInvestment[]): string {
  const { wear, market_hash_name: name } = skins[0];
  const floats = skins.flatMap((s) => (s.float_value === null ? [] : [s.float_value]));
  const kind = wear ?? containerKind(name) ?? 'Artículo';
  if (floats.length === 0) return kind;
  const average = floats.reduce((total, value) => total + value, 0) / floats.length;
  return `${kind} · ${floats.length > 1 ? 'Float medio' : 'Float'} ${formatAmount(average, 4)}`;
}

function summarize<T extends Item>(items: T[], valueOf: (item: T) => number) {
  const sum = (pick: (item: T) => number) => items.reduce((total, item) => total + pick(item), 0);
  return {
    lots: items
      .map((item) => {
        const valueEur = valueOf(item);
        return {
          item,
          buyPriceEur: item.buy_price_eur,
          valueEur,
          pnlPct:
            item.total_invested_eur > 0 ? (valueEur / item.total_invested_eur - 1) * 100 : null,
        };
      })
      .sort((a, b) => (b.item.buy_date ?? '').localeCompare(a.item.buy_date ?? '')),
    amount: sum((item) => item.amount),
    investedEur: sum((item) => item.total_invested_eur),
    valueEur: sum(valueOf),
  };
}

export function getCryptoDetail(
  cryptos: CryptoInvestment[],
  mode: ValuationMode
): AssetDetail<CryptoInvestment> {
  const quoted = cryptos.find((c) => c.current_price_eur > 0) ?? cryptos[0];
  return {
    ...summarize(cryptos, (c) => getCryptoValue(c, mode)),
    ref: { type: 'crypto', key: quoted.asset_key },
    name: quoted.symbol.trim().toUpperCase(),
    subtitle: quoted.asset_key,
    isContainer: false,
    marketPriceEur: quoted.current_price_eur,
    priceEur: getCryptoValuationPrice(quoted.current_price_eur, mode),
    historyFactor: getCryptoValuationPrice(1, mode),
    change: quoted.price_changes['1d'],
  };
}

export function getSkinDetail(
  skins: SkinInvestment[],
  mode: ValuationMode
): AssetDetail<SkinInvestment> {
  const quoted = skins.find((s) => getEffectiveSkinPrice(s) > 0) ?? skins[0];
  return {
    ...summarize(skins, (s) => getSkinValue(s, mode)),
    ref: { type: 'skin', key: quoted.asset_key },
    name: quoted.market_hash_name,
    subtitle: describeSkins(skins),
    isContainer: !quoted.wear && containerKind(quoted.market_hash_name) !== null,
    marketPriceEur: getEffectiveSkinPrice(quoted),
    priceEur: getSkinValuationPrice(quoted, mode),
    // Son ventas de CSFloat, aunque el precio actual venga de otro mercado
    historyFactor: mode === 'net' ? applySkinFee(1, 'csfloat') : 1,
    change: quoted.price_changes['1d'],
  };
}
