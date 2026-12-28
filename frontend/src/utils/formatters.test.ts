import { describe, expect, test } from 'vitest';
import { explainNumber, parseNumber, parseOptionalNumber, parseUnits, toInputValue } from './formatters';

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
