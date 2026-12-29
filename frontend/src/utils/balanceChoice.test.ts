import { describe, expect, test } from 'vitest';
import type { StablecoinBalance } from '../types/api';
import { defaultTarget, proposedCoins, readBalance } from './balanceChoice';

const coin = (id: number, amount: number, values: Partial<StablecoinBalance> = {}): StablecoinBalance => ({
  id,
  version: `v${id}`,
  symbol: 'USDT',
  amount,
  location: null,
  price_eur: 0.8,
  value_eur: amount * 0.8,
  ...values,
});
const balances = [coin(1, 10), coin(2, 200), coin(3, 500, { symbol: 'EURC', price_eur: 1 })];

describe('qué saldo se propone', () => {
  test('al pagar, el primero que llega', () => {
    expect(defaultTarget(balances, 'spend', 100)).toBe('2');
    expect(defaultTarget(balances, 'spend', null)).toBe('1');
    expect(defaultTarget(balances, 'spend', 9999)).toBe('none');
    expect(defaultTarget([], 'spend', 5)).toBe('none');
  });

  test('al pagar, vale el saldo justo aunque el importe traiga ruido de los decimales', () => {
    const exact = [coin(4, 0.3, { symbol: 'EURC', price_eur: 1, value_eur: 0.3 })];
    expect(defaultTarget(exact, 'spend', 3 * 0.1)).toBe('4');
    expect(defaultTarget(exact, 'spend', 0.31)).toBe('none');
  });

  test('al cobrar, el primero o uno nuevo', () => {
    expect(defaultTarget(balances, 'collect', 9999)).toBe('1');
    expect(defaultTarget([], 'collect', 5)).toBe('new:USDT');
  });
});

test('propone las monedas que equivalen al importe', () => {
  expect(proposedCoins('2', balances, 100, 0.8)).toBe('125');
  expect(proposedCoins('3', balances, 100, 0.8)).toBe('100');
  expect(proposedCoins('new:USDC', balances, 10, 0.75)).toBe('13,3333');
  expect(proposedCoins('new:EURC', balances, 10, 0.75)).toBe('10');
  expect(proposedCoins('2', balances, null, 0.8)).toBe('');
  expect(proposedCoins('none', balances, 100, 0.8)).toBe('');
});

describe('lo que se envía', () => {
  test.each([
    ['none', '', undefined],
    ['2', '12,5', { id: 2, version: 'v2', amount: 12.5 }],
    ['new:USDC', '3', { symbol: 'USDC', amount: 3 }],
  ])('%s', (target, amount, balance) => {
    expect(readBalance(target, amount, balances, 'collect')).toEqual({ balance });
  });

  test('avisa si la cantidad no vale o el saldo no llega', () => {
    expect(readBalance('2', '', balances, 'spend')).toHaveProperty('error');
    expect(readBalance('1', '11', balances, 'spend')).toHaveProperty('error');
    expect(readBalance('1', '11', balances, 'collect')).toHaveProperty('balance');
    expect(readBalance('99', '1', balances, 'spend')).toHaveProperty('error');
  });
});
