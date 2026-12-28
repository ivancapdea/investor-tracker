import { expect, test } from 'vitest';
import cases from '../../../tests/comisiones.json';
import type { SkinInvestment } from '../types/investments';
import { applySkinFee, getCryptoValuationPrice } from './formatters';

/** Los mismos casos que tests/test_dominio.py: el servidor y la página deben coincidir. */
test.each(cases)('comisión de $market', ({ market, price, net }) => {
  const result =
    market === 'crypto'
      ? getCryptoValuationPrice(price, 'net')
      : applySkinFee(price, market as SkinInvestment['price_source']);
  expect(result).toBeCloseTo(net, 10);
});
