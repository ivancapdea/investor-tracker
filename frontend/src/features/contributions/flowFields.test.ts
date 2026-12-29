import { describe, expect, test } from 'vitest';
import type { CashFlow } from '../../types/api';
import { counterpartyLabel, emptyFlow, flowToForm, readFlow, suggestPrice, type FlowForm } from './flowFields';

const form = (values: Partial<FlowForm>): FlowForm => ({
  ...emptyFlow('2026-01-02'),
  amount: '100',
  counterparty: 'bank',
  ...values,
});

describe('leer el formulario', () => {
  test('un euro no lleva precio', () => {
    expect(readFlow(form({ symbol: ' eur ', price: '7', location: ' Binance ' }))).toEqual({
      payload: {
        kind: 'deposit',
        day: '2026-01-02',
        amount: 100,
        symbol: 'EUR',
        price: 1,
        price_currency: 'EUR',
        counterparty: 'bank',
        location: 'Binance',
        note: null,
      },
    });
  });

  test('una moneda lleva el precio de ese día', () => {
    const read = readFlow(form({ symbol: 'btc', amount: '0,5', price: '30000,5', priceCurrency: 'USD', day: '' }));
    expect(read).toMatchObject({
      payload: { symbol: 'BTC', amount: 0.5, price: 30000.5, price_currency: 'USD', day: null },
    });
  });

  test.each([
    [{ amount: '0' }, 'mayor que 0'],
    [{ amount: '1.000' }, 'puede ser'],
    [{ symbol: ' ' }, 'moneda'],
    [{ symbol: 'BTC', price: '' }, 'precio'],
    [{ counterparty: '' }, 'viene'],
    [{ kind: 'withdrawal', counterparty: '' }, 'adónde'],
  ] as [Partial<FlowForm>, string][])('avisa de lo que falta: %o', (values, text) => {
    expect(readFlow(form(values))).toEqual({ error: expect.stringContaining(text) });
  });
});

test('abrir y guardar sin tocar nada deja lo mismo', () => {
  const flow: CashFlow = {
    id: 'a',
    version: 'v',
    kind: 'withdrawal',
    day: null,
    symbol: 'USDT',
    amount: 12.5,
    price: 1,
    price_currency: 'USD',
    value_eur: 11,
    counterparty: 'unknown',
    location: 'KuCoin',
    note: 'algo',
    imported: true,
  };
  const { id, version, value_eur, imported, ...rest } = flow;
  expect([id, version, value_eur, imported]).toHaveLength(4);
  expect(readFlow(flowToForm(flow))).toEqual({ payload: rest });
});

test('las monedas estables proponen su precio', () => {
  expect(suggestPrice('usdt')).toEqual({ price: '1', priceCurrency: 'USD' });
  expect(suggestPrice('EURC')).toEqual({ price: '1', priceCurrency: 'EUR' });
  expect(suggestPrice('BTC')).toBeNull();
});

test('el origen y el destino se nombran distinto', () => {
  expect(counterpartyLabel('deposit', 'bank')).not.toBe(counterpartyLabel('withdrawal', 'bank'));
});
