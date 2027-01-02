import type { ReactElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, test, vi } from 'vitest';
import { StablecoinModal } from '../features/assets/StablecoinModal';
import { FlowForm } from '../features/contributions/FlowForm';
import { MoveModal, type MoveStart } from '../features/transfers/MoveModal';
import { PlaceBar } from '../features/transfers/PlaceBar';
import { TransferRow } from '../features/transfers/TransfersModal';
import type { MovableCoin } from '../features/transfers/places';
import type { CashFlow, StablecoinBalance } from '../types/api';
import { BalanceFields } from './BalanceFields';
import { AddInvestmentModal } from './AddInvestmentModal';
import { EditInvestmentModal, type EditableItem } from './EditInvestmentModal';
import { SellInvestmentModal, type SellableItem } from './SellInvestmentModal';

vi.mock('../services/api', () => ({})); // aquí no se guarda nada, y pide un navegador

const nothing = () => undefined;
const purchase = { id: '1', version: 'v1', amount: 7.125, buy_date: '2026-01-02', fee_eur: 0, added_cost_eur: 0 };
const crypto: EditableItem = { ...purchase, tipo: 'crypto', symbol: 'ADA', buy_price: 0.5, buy_price_eur: 0.4321 };
const skin: EditableItem = { ...purchase, tipo: 'skin', amount: 3, buy_price: 12, buy_price_eur: 12 };
const forSale: SellableItem = {
  ...purchase,
  tipo: 'crypto',
  name: 'ADA',
  buy_price: 0.5,
  buy_price_eur: 0.4321,
  current_price: 0.6543,
  places: [
    { place: 'Ledger', amount: 5.3125 },
    { place: null, amount: 1.8125 },
  ],
};

const add = { isOpen: true, onClose: nothing, onReload: nothing, stablecoins: [], knownPlaces: [], isAnonymized: false };
const edit = { onClose: nothing, onReload: nothing, isAnonymized: false };
const sell = (isAnonymized: boolean) => (
  <SellInvestmentModal item={forSale} stablecoins={[]} onClose={nothing} onReload={nothing} isAnonymized={isAnonymized} />
);

const balance: StablecoinBalance = {
  id: 1,
  version: 'v1',
  symbol: 'USDT',
  amount: 7.125,
  location: null,
  price_eur: 1,
  value_eur: 7,
};
const stablecoin = (isAnonymized: boolean, saved: StablecoinBalance | null) => (
  <StablecoinModal
    balance={saved}
    isAnonymized={isAnonymized}
    onClose={nothing}
    onSaved={async () => undefined}
  />
);

const ada: MovableCoin = { type: 'crypto', key: 'ada', symbol: 'ADA', priceEur: 0.5, places: forSale.places! };
const move = (start: MoveStart, isAnonymized = false, coins = [ada]) => (
  <MoveModal
    coins={coins}
    known={['Ledger', 'KuCoin']}
    start={start}
    isAnonymized={isAnonymized}
    onClose={nothing}
    onChanged={async () => undefined}
  />
);

const windows: [string, ReactElement][] = [
  ['añadir cripto', <AddInvestmentModal {...add} />],
  ['añadir skin', <AddInvestmentModal {...add} preset={{ tipo: 'skin', marketHashName: 'X', wear: '' }} />],
  ['editar cripto', <EditInvestmentModal {...edit} item={crypto} />],
  ['editar skin', <EditInvestmentModal {...edit} item={skin} />],
  ['vender', sell(false)],
  ['moneda estable', stablecoin(false, null)],
  ['mover', move({ key: 'ada' })],
  ['indicar dónde está', move({ from: null })],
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

const flow: CashFlow = {
  id: 'a',
  version: 'v1',
  kind: 'deposit',
  day: '2026-01-02',
  symbol: 'USDT',
  amount: 7.125,
  price: 1,
  price_currency: 'USD',
  value_eur: 6,
  counterparty: 'bank',
  location: null,
  note: null,
  imported: false,
};
const flowForm = (saved: CashFlow | null, isAnonymized = false) =>
  renderToStaticMarkup(
    <FlowForm
      flow={saved}
      isAnonymized={isAnonymized}
      onBusy={nothing}
      onCancel={nothing}
      onSaved={nothing}
      onFailed={nothing}
    />
  );

test.each([null, flow])('formulario de aportaciones: etiquetas y primer campo', (saved) => {
  const html = flowForm(saved);
  const ids = html.match(/<(input|select)\b[^>]*>/g)!.map((field) => /\bid="([^"]+)"/.exec(field)?.[1]);
  expect(all(html, /<label for="([^"]+)"/g).sort()).toEqual(ids.sort());
  expect(html.match(/data-autofocus/g)).toHaveLength(1);
});

test('en modo privacidad se tapan las cifras de una aportación guardada', () => {
  for (const id of ['flow-amount', 'flow-price', 'flow-note']) {
    expect(flowForm(flow, true)).toMatch(new RegExp(`<input[^>]*id="${id}"[^>]*field-private`));
  }
  expect(flowForm(null, true)).not.toContain('field-private');
});

test.each([true, false])('las monedas calculadas se tapan en modo privacidad: %s', (isAnonymized) => {
  const html = renderToStaticMarkup(
    <BalanceFields
      id="x"
      use="collect"
      balances={[balance]}
      target="1"
      amount="120000"
      isAnonymized={isAnonymized}
      onTarget={nothing}
      onAmount={nothing}
    />
  );
  expect(/<input[^>]*>/.exec(html)![0].includes('field-private')).toBe(isAnonymized);
});

test('ninguna pregunta sobre el dinero viene contestada', () => {
  for (const element of [<AddInvestmentModal {...add} />, sell(false), stablecoin(false, null)]) {
    const radios = renderToStaticMarkup(element).match(/<input[^>]*type="radio"[^>]*>/g)!;
    expect(radios).toHaveLength(2);
    expect(radios.join('')).not.toContain('checked=""');
  }
});

test('en modo privacidad la venta no enseña cuánto tienes ni a qué precio lo compraste', () => {
  const shown = renderToStaticMarkup(sell(false));
  const hidden = renderToStaticMarkup(sell(true));
  for (const figure of ['7,125', '0,4321']) {
    expect(shown).toContain(figure);
    expect(hidden).not.toContain(figure);
  }
});

test('en modo privacidad se tapan los campos ya rellenos hasta entrar en ellos', () => {
  const forms = [
    [<EditInvestmentModal {...edit} isAnonymized item={crypto} />, ['edit-amount', 'edit-price', 'edit-fee']],
    [<EditInvestmentModal {...edit} isAnonymized item={skin} />, ['edit-units', 'edit-skin-price', 'edit-fee']],
    [sell(true), ['sell-amount', 'sell-price']],
    [stablecoin(true, balance), ['stablecoin-amount']],
  ] as const;
  for (const [element, ids] of forms) {
    const html = renderToStaticMarkup(element);
    for (const id of ids) {
      const field = new RegExp(`<input[^>]* id="${id}"[^>]*>|<input id="${id}"[^>]*>`).exec(html)![0];
      expect(field).toContain('field-private');
      // Empezar en un campo relleno lo destaparía
      expect(field.includes('data-autofocus') && !field.includes('value=""')).toBe(false);
    }
  }
});

test('mover propone de dónde y nunca el mismo sitio como destino', () => {
  const html = renderToStaticMarkup(move({ key: 'ada', from: 'Ledger' }));
  expect(html).toContain('Mover de cuenta');
  expect(/<select id="move-to".*?<\/select>/.exec(html)![0]).not.toContain('Ledger');
  expect(renderToStaticMarkup(move({ key: 'ada', from: null }))).not.toContain('move-received');
});

test('lo que está sin ubicar se puede indicar de una vez', () => {
  const both = [ada, { ...ada, key: 'dot', symbol: 'DOT' }];
  const html = renderToStaticMarkup(move({ from: null }, false, both));
  expect(html).toContain('Todas las que están sin ubicar (2)');
  expect(html).not.toContain('move-sent');
  expect(renderToStaticMarkup(move({ key: 'dot', from: null }, false, both))).toContain('move-sent');
});

test('en modo privacidad no se enseña cuánto hay en cada sitio', () => {
  const pieces = (isAnonymized: boolean) =>
    [
      move({ key: 'ada' }, isAnonymized),
      sell(isAnonymized),
      <PlaceBar places={ada.places} known={['Ledger']} isAnonymized={isAnonymized} />,
      <TransferRow
        transfer={{
          id: 't',
          asset_type: 'crypto',
          symbol: 'ADA',
          day: '2026-01-02',
          sent: 5.3125,
          received: 5.25,
          fee: 0.0625,
          fee_eur: 0.03,
          origin: 'Ledger',
          destination: 'KuCoin',
        }}
        isAnonymized={isAnonymized}
        isBusy={false}
        onUndo={nothing}
      />,
    ].map((piece) => renderToStaticMarkup(piece));
  for (const html of pieces(false)) expect(html).toContain('5,3125');
  for (const html of pieces(true)) {
    expect(html).not.toMatch(/5,3125|0,0625/);
    expect(html).not.toContain('width:'); // la barra diría la proporción
  }
});
