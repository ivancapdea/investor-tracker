import type { PortfolioResponse } from '../../types/api';
import { explainNumber, parseNumber, toInputValue } from '../../utils/formatters';

/** Cómo se llama a lo que no se ha indicado dónde está: su lugar es null. */
export const UNPLACED = 'Sin ubicar';
export const placeName = (place: string | null) => place ?? UNPLACED;

const COLORS = ['#3987e5', '#199e70', '#c98500', '#9085e9', '#d55181'];

/** Cada lugar conserva su color aunque cambie lo que hay en él. */
export const placeColor = (place: string | null, known: string[]) =>
  place === null ? '#71717a' : COLORS[Math.max(0, known.indexOf(place)) % COLORS.length];

export interface PlacedAmount {
  place: string | null;
  amount: number;
}

/** Una moneda que se puede mover y dónde está, de más a menos. */
export interface MovableCoin {
  type: 'crypto' | 'cash';
  key: string;
  symbol: string;
  /** 0 sin cotización. */
  priceEur: number;
  places: PlacedAmount[];
}

export function movableCoins({
  assets,
  stablecoins,
  places,
}: Pick<PortfolioResponse, 'assets' | 'stablecoins' | 'places'>): MovableCoin[] {
  const mostFirst = (found: PlacedAmount[]) =>
    found.sort((a, b) => Number(a.place === null) - Number(b.place === null) || b.amount - a.amount);
  const coins = assets
    .filter((asset) => asset.asset_type === 'crypto')
    .map((asset) => ({
      type: 'crypto' as const,
      key: asset.asset_key,
      symbol: asset.asset_name,
      priceEur: asset.gross.price_eur,
      places: mostFirst(
        places.flatMap(({ name, coins }) =>
          coins.filter((c) => c.asset_key === asset.asset_key).map((c) => ({ place: name, amount: c.amount }))
        )
      ),
    }));
  const stable = [...new Map(stablecoins.map((coin) => [coin.symbol, coin.price_eur]))].map(
    ([symbol, priceEur]) => ({
      type: 'cash' as const,
      key: symbol,
      symbol,
      priceEur,
      places: mostFirst(
        places.flatMap(({ name, stablecoins: here }) =>
          here.filter((c) => c.symbol === symbol).map((c) => ({ place: name, amount: c.amount }))
        )
      ),
    })
  );
  return [...coins, ...stable].filter((coin) => coin.places.length > 0);
}

interface MoveFields {
  from: PlacedAmount;
  sentText: string;
  /** Vacío al indicar dónde está algo: llega todo. */
  receivedText: string;
  /** null: falta su nombre. */
  destination: string | null;
  isAnonymized: boolean;
}

/** Lo que se mueve, o qué hay que corregir antes. */
export function readMove({ from, sentText, receivedText, destination, isAnonymized }: MoveFields):
  | { sent: number; received: number; destination: string }
  | { error: string } {
  const isPlacing = from.place === null;
  const sent = parseNumber(sentText);
  const received = isPlacing ? sent : parseNumber(receivedText);
  if (!(sent > 0)) {
    return { error: explainNumber(sentText) ?? (isPlacing ? 'Escribe la cantidad.' : 'Escribe cuánto ha salido.') };
  }
  if (sent > from.amount) {
    return {
      error: isAnonymized
        ? `En «${placeName(from.place)}» no hay tanto.`
        : `En «${placeName(from.place)}» solo hay ${toInputValue(from.amount)}.`,
    };
  }
  if (!(received > 0)) return { error: explainNumber(receivedText) ?? 'Escribe cuánto ha llegado.' };
  if (received > sent) return { error: 'No puede llegar más de lo que ha salido.' };
  if (!destination) return { error: 'Escribe el nombre del lugar.' };
  return { sent, received, destination };
}

/** Lo que no ha llegado, sin el ruido de los decimales de JavaScript; null si aún no se sabe. */
export function feeOf(sentText: string, receivedText: string): number | null {
  const fee = parseNumber(sentText) - parseNumber(receivedText);
  return fee >= 0 ? Number(fee.toFixed(12)) : null;
}

/** De dónde se propone sacar lo que se vende: de donde más hay, si allí hay bastante. */
export function proposedPlace(places: PlacedAmount[], amount: number): string | null {
  const named = places.filter((p) => p.place !== null);
  return named.find((p) => p.amount >= (amount > 0 ? amount : 0))?.place ?? null;
}

/** Si vender tanto sin decir de dónde se llevaría también unidades de un lugar con nombre. */
export const takesFromElsewhere = (places: PlacedAmount[], place: string | null, amount: number) =>
  place === null && amount > (places.find((p) => p.place === null)?.amount ?? 0);
