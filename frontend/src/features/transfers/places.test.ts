import { expect, test } from 'vitest';
import { feeOf, movableCoins, placeColor, proposedPlace, readMove, takesFromElsewhere } from './places';
import type { PortfolioResponse } from '../../types/api';

const figures = { price_eur: 2, value_eur: 0, pnl_eur: 0, pnl_percentage: 0 };
const part = { asset_key: 'solana', asset_name: 'SOL', total_invested_eur: 1, gross: figures, net: figures };
const data = {
  assets: [
    { asset_type: 'crypto', asset_key: 'solana', asset_name: 'SOL', gross: figures },
    { asset_type: 'skin', asset_key: 'Caja', asset_name: 'Caja', gross: figures },
  ],
  stablecoins: [
    { symbol: 'USDT', price_eur: 0.9 },
    { symbol: 'USDT', price_eur: 0.9 },
  ],
  places: [
    { name: 'KuCoin', coins: [{ ...part, amount: 1 }], stablecoins: [{ symbol: 'USDT', amount: 5 }] },
    { name: 'Ledger', coins: [{ ...part, amount: 3 }], stablecoins: [] },
    { name: null, coins: [{ ...part, amount: 9 }], stablecoins: [] },
  ],
} as unknown as PortfolioResponse;

test('cada moneda con sus lugares, de más a menos y sin ubicar al final', () => {
  const [sol, usdt, ...rest] = movableCoins(data);
  expect(rest).toEqual([]);
  expect(sol).toMatchObject({ type: 'crypto', key: 'solana', priceEur: 2 });
  expect(sol.places.map((p) => p.place)).toEqual(['Ledger', 'KuCoin', null]);
  expect(usdt).toEqual({ type: 'cash', key: 'USDT', symbol: 'USDT', priceEur: 0.9, places: [{ place: 'KuCoin', amount: 5 }] });
});

const move = { from: { place: 'KuCoin', amount: 2 }, sentText: '1,5', receivedText: '1,4', destination: 'Ledger', isAnonymized: false };

test('lo que se mueve', () => {
  expect(readMove(move)).toEqual({ sent: 1.5, received: 1.4, destination: 'Ledger' });
  expect(readMove({ ...move, from: { place: null, amount: 2 }, receivedText: '' })).toEqual({
    sent: 1.5,
    received: 1.5,
    destination: 'Ledger',
  });
});

test.each([
  [{ sentText: '' }, 'Escribe cuánto ha salido.'],
  [{ sentText: '3' }, 'En «KuCoin» solo hay 2.'],
  [{ sentText: '3', isAnonymized: true }, 'En «KuCoin» no hay tanto.'],
  [{ receivedText: '' }, 'Escribe cuánto ha llegado.'],
  [{ receivedText: '1,6' }, 'No puede llegar más de lo que ha salido.'],
  [{ destination: null }, 'Escribe el nombre del lugar.'],
])('qué falta: %o', (change, error) => {
  expect(readMove({ ...move, ...change })).toEqual({ error });
});

test('la comisión no arrastra los decimales de JavaScript', () => {
  expect(feeOf('0,3', '0,1')).toBe(0.2);
  expect(feeOf('1', '1')).toBe(0);
  expect([feeOf('1', ''), feeOf('1', '2')]).toEqual([null, null]);
});

test('la venta propone el lugar en el que hay bastante', () => {
  const places = [{ place: 'Ledger', amount: 3 }, { place: 'KuCoin', amount: 1 }, { place: null, amount: 9 }];
  expect([NaN, 2, 3, 4].map((amount) => proposedPlace(places, amount))).toEqual(['Ledger', 'Ledger', 'Ledger', null]);
});

test('avisa si lo vendido no cabe en lo que está sin ubicar', () => {
  const places = [{ place: 'Ledger', amount: 3 }, { place: null, amount: 2 }];
  expect([NaN, 2, 2.5].map((amount) => takesFromElsewhere(places, null, amount))).toEqual([false, false, true]);
  expect(takesFromElsewhere(places.slice(0, 1), null, 1)).toBe(true);
  expect(takesFromElsewhere(places, 'Ledger', 9)).toBe(false); // lo rechaza el servidor
});

test('un lugar conserva su color al cambiar los demás', () => {
  expect(placeColor('Ledger', ['KuCoin', 'Ledger'])).toBe(placeColor('Ledger', ['Kraken', 'Ledger', 'Binance']));
  expect(placeColor(null, [])).toBe('#71717a');
});
