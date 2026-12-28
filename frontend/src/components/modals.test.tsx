import type { ReactElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, test, vi } from 'vitest';
import { StablecoinModal } from '../features/assets/StablecoinModal';
import { AddInvestmentModal } from './AddInvestmentModal';
import { EditInvestmentModal, type EditableItem } from './EditInvestmentModal';
import { SellInvestmentModal, type SellableItem } from './SellInvestmentModal';

vi.mock('../services/api', () => ({})); // aquí no se guarda nada, y pide un navegador

const nothing = () => undefined;
const purchase = { id: '1', version: 'v1', amount: 7.125, buy_date: '2026-01-02', fee_eur: 0 };
const crypto: EditableItem = { ...purchase, tipo: 'crypto', symbol: 'ADA', buy_price: 0.5, buy_price_eur: 0.4321 };
const skin: EditableItem = { ...purchase, tipo: 'skin', amount: 3, buy_price: 12, buy_price_eur: 12 };
const forSale: SellableItem = {
  ...purchase,
  tipo: 'crypto',
  name: 'ADA',
  buy_price: 0.5,
  buy_price_eur: 0.4321,
  current_price: 0.6543,
};

const add = { isOpen: true, onClose: nothing, onSuccess: nothing };
const edit = { onClose: nothing, onReload: nothing, isAnonymized: false };
const sell = (isAnonymized: boolean) => (
  <SellInvestmentModal item={forSale} onClose={nothing} onReload={nothing} isAnonymized={isAnonymized} />
);

const windows: [string, ReactElement][] = [
  ['añadir cripto', <AddInvestmentModal {...add} />],
  ['añadir skin', <AddInvestmentModal {...add} preset={{ tipo: 'skin', marketHashName: 'X', wear: '' }} />],
  ['editar cripto', <EditInvestmentModal {...edit} item={crypto} />],
  ['editar skin', <EditInvestmentModal {...edit} item={skin} />],
  ['vender', sell(false)],
  ['moneda estable', <StablecoinModal balance={null} onClose={nothing} onSaved={async () => undefined} />],
];

const all = (html: string, pattern: RegExp) => [...html.matchAll(pattern)].map((match) => match[1]);

describe.each(windows)('ventana de %s', (_name, element) => {
  const html = renderToStaticMarkup(element);

  test('tiene nombre', () => {
    const [titleId] = all(html, /<dialog[^>]* aria-labelledby="([^"]+)"/g);
    expect(html).toContain(`<h2 id="${titleId}"`);
  });

  test('cada campo tiene su etiqueta', () => {
    const fields = html.match(/<(input|select)\b[^>]*>/g)!;
    const ids = fields.map((field) => /\bid="([^"]+)"/.exec(field)?.[1]);
    expect(ids.length).toBeGreaterThan(1);
    expect(all(html, /<label for="([^"]+)"/g).sort()).toEqual(ids.sort());
  });

  test('empieza en un solo campo', () => {
    expect(html.match(/data-autofocus/g)).toHaveLength(1);
  });
});

test('en modo privacidad la venta no enseña cuánto tienes ni a qué precio lo compraste', () => {
  const shown = renderToStaticMarkup(sell(false));
  const hidden = renderToStaticMarkup(sell(true));
  for (const figure of ['7,125', '0,4321']) {
    expect(shown).toContain(figure);
    expect(hidden).not.toContain(figure);
  }
});
