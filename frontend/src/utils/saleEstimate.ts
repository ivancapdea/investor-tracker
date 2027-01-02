/** Lo que hace falta saber de una compra para estimar su venta. */
interface Purchase {
  tipo: 'crypto' | 'skin';
  amount: number;
  buy_price_eur: number;
  /** Lo que cuestan, además de su precio, las unidades que quedan: comisiones de compra y de traspasos. */
  added_cost_eur: number;
}

/** Precio en USD para crypto y en EUR para skins. */
interface Sale {
  amount: number;
  price: number;
  feeEur: number;
}

/**
 * Resultado aproximado de una venta mientras se escribe. El definitivo lo calcula el servidor al
 * guardarla: los casos de tests/ventas.json comprueban que los dos coinciden.
 */
export function estimateSale(purchase: Purchase, sale: Sale, usdEurRate: number) {
  const received = sale.price * sale.amount;
  const receivedEur = purchase.tipo === 'crypto' ? received * usdEurRate : received;
  // Lo añadido al precio se reparte por unidades vendidas
  const costEur =
    purchase.buy_price_eur * sale.amount + (purchase.added_cost_eur * sale.amount) / purchase.amount;
  const pnlEur = receivedEur - sale.feeEur - costEur;
  return {
    received,
    receivedEur,
    pnlEur,
    pnlPercentage: costEur > 0 ? (pnlEur / costEur) * 100 : 0,
    remaining: Math.max(0, purchase.amount - sale.amount),
  };
}
