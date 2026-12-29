import { describe, expect, test } from 'vitest';
import { describeBackup, describeOutsideBackup } from './backupStatus';

const now = new Date(2026, 4, 10, 12, 0);
const hoursAgo = (hours: number) => new Date(now.getTime() - hours * 3600_000).toISOString();

describe('copia diaria', () => {
  test('avisa si no hay ninguna o si lleva más de un día sin hacerse', () => {
    expect(describeBackup(null, now)).toEqual({ text: 'Todavía no hay ninguna copia automática', isLate: true });
    expect(describeBackup(hoursAgo(24), now).isLate).toBe(false);
    expect(describeBackup(hoursAgo(26), now).isLate).toBe(true);
  });
});

describe('copia fuera del disco', () => {
  test('sin configurar informa, pero no es un fallo', () => {
    expect(describeOutsideBackup({ enabled: false, last_at: null, failed: false }, now)).toEqual({
      text: 'Sin copia fuera de este disco',
      isLate: false,
    });
  });

  test('recién arrancada todavía no se ha intentado', () => {
    expect(describeOutsideBackup({ enabled: true, last_at: null, failed: false }, now)).toEqual({
      text: 'Copia fuera del disco: pendiente',
      isLate: false,
    });
  });

  test('avisa de un fallo aunque haya una copia reciente', () => {
    expect(describeOutsideBackup({ enabled: true, last_at: hoursAgo(2), failed: true }, now).isLate).toBe(true);
    expect(describeOutsideBackup({ enabled: true, last_at: null, failed: true }, now)).toEqual({
      text: 'No se ha podido copiar fuera del disco: comprueba que la carpeta está disponible',
      isLate: true,
    });
  });

  test('dice cuándo se hizo y avisa si se ha quedado atrás', () => {
    const recent = describeOutsideBackup({ enabled: true, last_at: hoursAgo(2), failed: false }, now);
    expect(recent.text).toMatch(/^Fuera del disco: /);
    expect(recent.isLate).toBe(false);
    expect(describeOutsideBackup({ enabled: true, last_at: hoursAgo(26), failed: false }, now).isLate).toBe(true);
  });
});
