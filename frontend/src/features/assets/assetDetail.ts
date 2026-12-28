import type { Asset, CryptoInvestment, SkinInvestment } from '../../types/api';
import { formatAmount } from '../../utils/formatters';

/** Lo que muestra la ficha, igual para criptomonedas y skins. */
export interface AssetDetail<Item> {
  asset: Asset;
  name: string;
  subtitle: string;
  /** Caja, cápsula o paquete: usa otro icono. */
  isContainer: boolean;
  /** De la compra más reciente a la más antigua; al final, las que no tienen fecha. */
  lots: Item[];
}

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

const newestFirst = <Item extends { buy_date: string | null }>(lots: Item[]) =>
  lots.toSorted((a, b) => (b.buy_date ?? '').localeCompare(a.buy_date ?? ''));

export function getCryptoDetail(asset: Asset, cryptos: CryptoInvestment[]): AssetDetail<CryptoInvestment> {
  return {
    asset,
    name: asset.asset_name,
    subtitle: asset.asset_key,
    isContainer: false,
    lots: newestFirst(cryptos),
  };
}

export function getSkinDetail(asset: Asset, skins: SkinInvestment[]): AssetDetail<SkinInvestment> {
  const { market_hash_name: name, wear } = skins[0];
  return {
    asset,
    name,
    subtitle: describeSkins(skins),
    isContainer: !wear && containerKind(name) !== null,
    lots: newestFirst(skins),
  };
}
