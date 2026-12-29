import type { Aportacion, CashFlow, Counterparty } from '../../types/api';
import { isEuroStablecoin, STABLECOIN_SYMBOLS } from '../../types/investments';
import { explainNumber, parseNumber, toInputValue } from '../../utils/formatters';

type Kind = CashFlow['kind'];

/** Lo escrito en el formulario, sin interpretar. */
export interface FlowForm {
  kind: Kind;
  day: string;
  amount: string;
  symbol: string;
  price: string;
  priceCurrency: 'EUR' | 'USD';
  counterparty: Counterparty | '';
  location: string;
  note: string;
}

const COUNTERPARTIES: Record<Kind, Record<Counterparty, string>> = {
  deposit: {
    bank: 'Mi banco o tarjeta',
    own_wallet: 'Otra cuenta o cartera mía',
    spending: 'Un cobro o un regalo',
    unknown: 'No lo sé',
  },
  withdrawal: {
    bank: 'Mi banco o tarjeta',
    own_wallet: 'Otra cuenta o cartera mía',
    spending: 'Un pago',
    unknown: 'No lo sé',
  },
};

export const COUNTERPARTY_KEYS: readonly Counterparty[] = ['bank', 'own_wallet', 'spending', 'unknown'];

export const counterpartyName = (kind: Kind, counterparty: Counterparty) => COUNTERPARTIES[kind][counterparty];

/** Para la lista: 'Desde: Mi banco o tarjeta'. */
export function counterpartyLabel(kind: Kind, counterparty: Counterparty): string {
  if (counterparty === 'unknown') return kind === 'deposit' ? 'Origen desconocido' : 'Destino desconocido';
  return `${kind === 'deposit' ? 'Desde' : 'A'}: ${counterpartyName(kind, counterparty)}`;
}

export const emptyFlow = (today: string): FlowForm => ({
  kind: 'deposit',
  day: today,
  amount: '',
  symbol: 'EUR',
  price: '',
  priceCurrency: 'EUR',
  counterparty: '',
  location: '',
  note: '',
});

export const flowToForm = (flow: CashFlow): FlowForm => ({
  kind: flow.kind,
  day: flow.day ?? '',
  amount: toInputValue(flow.amount),
  symbol: flow.symbol,
  price: toInputValue(flow.price),
  priceCurrency: flow.price_currency,
  counterparty: flow.counterparty,
  location: flow.location ?? '',
  note: flow.note ?? '',
});

export const isEuro = (symbol: string) => symbol.trim().toUpperCase() === 'EUR';

/** Precio de una moneda estable; null si hay que escribirlo. */
export function suggestPrice(symbol: string): Pick<FlowForm, 'price' | 'priceCurrency'> | null {
  const stable = STABLECOIN_SYMBOLS.find((known) => known === symbol.trim().toUpperCase());
  return stable ? { price: '1', priceCurrency: isEuroStablecoin(stable) ? 'EUR' : 'USD' } : null;
}

/** Lo que hay que enviar o, si falta algo, qué. */
export function readFlow(form: FlowForm): { payload: Aportacion } | { error: string } {
  const amount = parseNumber(form.amount);
  if (!(amount > 0)) return { error: explainNumber(form.amount) ?? 'La cantidad debe ser mayor que 0.' };
  const symbol = form.symbol.trim().toUpperCase();
  if (!symbol) return { error: 'Indica la moneda: EUR o el símbolo de la criptomoneda.' };
  const price = isEuro(symbol) ? 1 : parseNumber(form.price);
  if (!(price > 0)) {
    return { error: explainNumber(form.price) ?? `Indica el precio de ${symbol} ese día: debe ser mayor que 0.` };
  }
  if (!form.counterparty) {
    return { error: form.kind === 'deposit' ? 'Indica de dónde viene el dinero.' : 'Indica adónde va el dinero.' };
  }
  return {
    payload: {
      kind: form.kind,
      day: form.day || null,
      amount,
      symbol,
      price,
      price_currency: isEuro(symbol) ? 'EUR' : form.priceCurrency,
      counterparty: form.counterparty,
      location: form.location.trim() || null,
      note: form.note.trim() || null,
    },
  };
}
