import { expect, test } from 'vitest';
import cases from '../../../tests/ventas.json';
import { estimateSale } from './saleEstimate';

/** Los mismos casos que tests/test_valoracion.py: lo estimado debe ser lo que se guarda. */
test.each(cases)('$caso', ({ tipo, amount, buy_price_eur, fee_eur, usd_eur_rate, ...sale }) => {
  const estimate = estimateSale(
    { tipo: tipo as 'crypto' | 'skin', amount, buy_price_eur, added_cost_eur: fee_eur },
    { amount: sale.sold, price: sale.price, feeEur: sale.sell_fee_eur },
    usd_eur_rate
  );
  expect(estimate.receivedEur).toBeCloseTo(sale.received_eur, 8);
  expect(estimate.pnlEur).toBeCloseTo(sale.pnl_eur, 8);
  expect(estimate.pnlPercentage).toBeCloseTo(sale.pnl_percentage, 8);
  expect(estimate.remaining).toBeCloseTo(sale.remaining, 8);
});
