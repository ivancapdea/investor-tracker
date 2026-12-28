import { afterEach, beforeEach, describe, expect, test, vi } from 'vitest';
import {
  describeDayChange,
  explainNumber,
  formatAmount,
  formatCurrency,
  formatDay,
  formatMaskedAmount,
  formatMaskedCurrency,
  formatMaskedPercentage,
  formatMaskedPnl,
  formatMaskedPrice,
  formatMoment,
  formatPrice,
  formatShare,
  formatShortDay,
  formatSince,
  formatWholePercentage,
  getFullSkinName,
  lacksBuyDate,
  oldestPriceDate,
  parseNumber,
  parseOptionalNumber,
  parseUnits,
  pnlColor,
  todayIso,
  toInputValue,
} from './formatters';

describe('parseNumber', () => {
  test.each([
    ['7', 7],
    ['1234', 1234],
    ['12,5', 12.5],
    ['1234,56', 1234.56],
    ['1.234,56', 1234.56],
    ['12.345.678,9', 12345678.9],
    ['1234.56', 1234.56],
    ['0.125', 0.125],
    ['.5', 0.5],
    [',5', 0.5],
    ['1,234', 1.234],
    ['0,00000012', 0.00000012],
    ['1.234.567', 1234567],
    ['1e2', 100],
    ['1.5E-7', 0.00000015],
    [' 3 ', 3],
    ['-5', -5],
  ])('lee «%s»', (text, value) => {
    expect(parseNumber(text)).toBe(value);
  });

  test.each(['12.000', '1.500', '1234.567', '-1.500'])('rechaza «%s»: el punto puede ser de miles o decimal', (text) => {
    expect(parseNumber(text)).toBeNaN();
  });

  test.each(['1,234.56', '1,234,567', '1.23,4', '12.34,5', '1.2.3', '1.2345.678', '.', ',', '-'])(
    'rechaza «%s»: los separadores no cuadran',
    (text) => {
      expect(parseNumber(text)).toBeNaN();
    }
  );

  test.each(['', '   ', 'abc', '12 €', '0x10', 'Infinity', 'NaN', '1e999'])('rechaza «%s»', (text) => {
    expect(parseNumber(text)).toBeNaN();
  });

  test.each([1.234, 12000, 1234.567, 0.00000012, 1e-7, 0.1 + 0.2, 98765432.10987])(
    'relee %d tal como lo escribe la app en un campo',
    (value) => {
      expect(parseNumber(toInputValue(value))).toBe(value);
    }
  );
});

test('parseOptionalNumber: vacío es 0, pero lo ambiguo no', () => {
  expect(parseOptionalNumber(' ')).toBe(0);
  expect(parseOptionalNumber('1,5')).toBe(1.5);
  expect(parseOptionalNumber('1.500')).toBeNaN();
});

describe('parseUnits', () => {
  test.each([
    ['3', 3],
    ['1e2', 100],
    ['1.234.567', 1234567],
  ])('lee «%s»', (text, value) => {
    expect(parseUnits(text)).toBe(value);
  });

  test.each(['1.500', '1,5', '2.7', '3 cajas', '9007199254740993', ''])('rechaza «%s»', (text) => {
    expect(parseUnits(text)).toBeNaN();
  });
});

describe('explainNumber', () => {
  test('propone cómo escribir un número ambiguo', () => {
    expect(explainNumber('12.000')).toBe('«12.000» puede ser 12000 o 12. Escribe 12000 o 12,000.');
    expect(explainNumber('1.500')).toBe('«1.500» puede ser 1500 o 1,5. Escribe 1500 o 1,500.');
  });

  test('explica los separadores al revés', () => {
    expect(explainNumber('1,234.56')).toBe(
      '«1,234.56» no se entiende: la coma separa los decimales. Escribe 1234,56.'
    );
  });

  test.each(['', '12', '1.234,56', 'abc'])('no dice nada de «%s»', (text) => {
    expect(explainNumber(text)).toBeNull();
  });
});

/** Intl separa el símbolo con un espacio que no parte la línea. */
const plain = (text: string) => text.replace(/\s/g, ' ');

describe('importes', () => {
  test.each([
    [1085.956, '1.085,96 €'],
    [1234567, '1.234.567,00 €'],
    [-0.5, '-0,50 €'],
    [0, '0,00 €'],
    [null, '0,00 €'],
    [NaN, '0,00 €'],
  ])('formatCurrency(%s)', (value, text) => {
    expect(plain(formatCurrency(value))).toBe(text);
  });

  test('en dólares', () => {
    expect(plain(formatCurrency(48217, 'USD'))).toBe('48.217,00 $');
  });

  test.each([
    [135, '135,00 €'],
    [1.239, '1,24 €'],
    [0.5, '0,50 €'],
    [0.12345, '0,1235 €'],
    [0.001234, '0,001234 €'],
    [0.00001234, '0,00001234 €'],
    [0, '0,00 €'],
  ])('un precio pequeño enseña más decimales: %s', (value, text) => {
    expect(plain(formatPrice(value))).toBe(text);
  });

  test.each([
    [12.5, '+12,50 €'],
    [-3, '-3,00 €'],
    [0, '0,00 €'],
    [0.001, '0,00 €'],
  ])('una ganancia lleva signo salvo si se ve como cero: %s', (value, text) => {
    expect(plain(formatMaskedPnl(value, false))).toBe(text);
  });

  test('porcentajes', () => {
    expect(plain(formatMaskedPercentage(113.854, false))).toBe('+113,85 %');
    expect(plain(formatMaskedPercentage(-0.001, false))).toBe('0,00 %');
    expect(plain(formatWholePercentage(17.6))).toBe('+18 %');
    expect(plain(formatShare(18.44))).toBe('18,4 %');
  });

  test('cantidades, sin ceros de relleno', () => {
    expect(formatAmount(1500)).toBe('1.500');
    expect(formatAmount(0.123456789)).toBe('0,12345679');
    expect(formatAmount(0.123456789, 2)).toBe('0,12');
  });

  test.each([
    [0.004, 'text-zinc-300'],
    [0.01, 'text-emerald-400'],
    [-0.01, 'text-rose-400'],
  ])('color de %s', (value, color) => {
    expect(pnlColor(value)).toBe(color);
  });
});

test('el modo privacidad no deja ver ninguna cifra', () => {
  const hidden = [
    formatMaskedCurrency(1234.5, true),
    formatMaskedPrice(1234.5, true, 'USD'),
    formatMaskedPnl(1234.5, true),
    formatMaskedPercentage(1234.5, true),
    formatMaskedAmount(1234.5, true),
  ];
  expect(hidden).toEqual(['•••• €', '•••• $', '•••• €', '•••• %', '••••']);
});

describe('fechas', () => {
  beforeEach(() => vi.useFakeTimers({ now: new Date(2026, 2, 10, 12, 0) }));
  afterEach(() => vi.useRealTimers());

  test('hoy, en hora local', () => {
    vi.setSystemTime(new Date(2026, 0, 5, 0, 1));
    expect(todayIso()).toBe('2026-01-05');
  });

  test('un día del servidor no cambia con la zona horaria', () => {
    expect(formatShortDay('2024-12-22')).toBe('22 dic');
    expect(formatDay('2024-12-22')).toBe('22 dic 2024');
  });

  test('desde cuándo se compara', () => {
    expect(formatSince('2026-03-09')).toBe('desde ayer');
    expect(formatSince('2026-03-01')).toBe('desde el 1 mar');
  });

  test.each([
    [{ cryptos: 2, skins: 0 }, '2026-03-01', 'en 24 h'],
    [{ cryptos: 2, skins: 1 }, null, 'en 24 h'],
    [{ cryptos: 2, skins: 1 }, '2026-03-09', 'desde ayer'],
    [{ cryptos: 0, skins: 1 }, '2026-03-01', 'desde el 1 mar'],
    [{ cryptos: 2, skins: 1 }, '2026-03-01', 'cripto en 24 h, skins desde el 1 mar'],
  ])('variación de hoy con %o y precios del %s', (counted, previousDay, text) => {
    expect(describeDayChange(counted, previousDay)).toBe(text);
  });

  test.each([
    [new Date(2026, 2, 10, 9, 5), 'hoy a las 9:05'],
    [new Date(2026, 2, 10, 1, 30), 'hoy a la 1:30'],
    [new Date(2026, 2, 9, 22, 10), 'ayer a las 22:10'],
    [new Date(2026, 1, 1, 22, 10), 'el 1 feb a las 22:10'],
  ])('momento %s', (date, text) => {
    expect(formatMoment(date)).toBe(text);
  });

  test('el precio menos reciente', () => {
    const at = (prices_updated_at: string | null) => ({ prices_updated_at });
    expect(oldestPriceDate([at('2026-03-02T00:00:00Z'), at(null), at('2026-03-01T00:00:00Z')])).toEqual(
      new Date('2026-03-01T00:00:00Z')
    );
    expect(oldestPriceDate([at(null)])).toBeNull();
  });
});

test.each([
  ['AK-47 | Redline', 'Field-Tested', 'AK-47 | Redline (Field-Tested)'],
  ['AK-47 | Redline (Field-Tested)', 'Field-Tested', 'AK-47 | Redline (Field-Tested)'],
  [' Chroma Case ', null, 'Chroma Case'],
])('nombre completo de «%s»', (market_hash_name, wear, name) => {
  expect(getFullSkinName({ market_hash_name, wear })).toBe(name);
});

test('compras a las que les falta la fecha', () => {
  const purchase = (buy_date: string | null, buy_fx_estimated: boolean) =>
    lacksBuyDate({ buy_date, buy_fx_estimated });
  expect([purchase('2024-01-02', false), purchase('2024-01-02', true), purchase(null, false)]).toEqual([
    false,
    true,
    true,
  ]);
});
