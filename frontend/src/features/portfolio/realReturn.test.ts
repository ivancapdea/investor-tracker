import { describe, expect, test } from 'vitest';
import type { RealReturn } from '../../types/api';
import { annualText, splitOf, verdictOf } from './realReturn';

const real = (values: Partial<RealReturn>): RealReturn => ({
  contributed_eur: 1000,
  withdrawn_eur: 0,
  net_contributed_eur: 1000,
  unknown_in_eur: 0,
  unknown_out_eur: 0,
  value_eur: 1000,
  result_eur: 0,
  result_percentage: 0,
  worst_case_eur: 0,
  unreconciled_eur: 0,
  annual_pct: null,
  annual_missing: 'short',
  ...values,
});
const shares = (values: Partial<RealReturn>) => {
  const { parts, contributedAt } = splitOf(real(values));
  return [parts.map((part) => [part.key, part.eur, Math.round(part.share)]), contributedAt];
};

describe('reparto de lo aportado', () => {
  test('con pérdidas, la barra entera es lo aportado', () => {
    expect(shares({ withdrawn_eur: 250, value_eur: 500, result_eur: -250 })).toEqual([
      [
        ['withdrawn', 250, 25],
        ['value', 500, 50],
        ['lost', 250, 25],
      ],
      null,
    ]);
  });

  test('con ganancias, una marca señala hasta dónde llega lo aportado', () => {
    expect(shares({ withdrawn_eur: 500, value_eur: 1500, result_eur: 1000 })).toEqual([
      [
        ['withdrawn', 500, 25],
        ['value', 1500, 75],
      ],
      50,
    ]);
  });

  test('lo que no hay no ocupa sitio', () => {
    expect(shares({})).toEqual([[['value', 1000, 100]], null]);
    expect(shares({ value_eur: 0, result_eur: -1000 })).toEqual([[['lost', 1000, 100]], null]);
  });
});

test('dice si se ha ganado o perdido', () => {
  expect(verdictOf(-3)).toBe('Has perdido');
  expect(verdictOf(3)).toBe('Has ganado');
  expect(verdictOf(0.004)).toBe('Ni ganas ni pierdes');
});

test('la rentabilidad anual o por qué falta', () => {
  expect(annualText(real({ annual_pct: -12.345, annual_missing: null }), false)).toBe('-12,35\u00a0% al año');
  expect(annualText(real({ annual_pct: -12.345, annual_missing: null }), true)).toBe('•••• % al año');
  expect(annualText(real({}), false)).toContain('un año');
  expect(annualText(real({ annual_missing: 'undated' }), false)).toContain('fecha');
});
