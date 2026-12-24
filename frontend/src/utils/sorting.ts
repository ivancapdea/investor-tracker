export type SortDirection = 'desc' | 'asc';

export interface SortState<K extends string> {
  key: K;
  direction: SortDirection;
}

/**
 * Alterna el estado de ordenación: descendente -> ascendente -> orden por defecto (null).
 */
export function toggleSortState<K extends string>(
  current: SortState<K> | null,
  key: K
): SortState<K> | null {
  if (!current || current.key !== key) {
    return { key, direction: 'desc' };
  }
  if (current.direction === 'desc') {
    return { key, direction: 'asc' };
  }
  return null;
}

/**
 * Compara dos valores (texto, número o null/undefined), enviando siempre los valores nulos al final.
 */
export function compareSortableValues(
  a: string | number | null | undefined,
  b: string | number | null | undefined,
  direction: SortDirection
): number {
  const aMissing = a === null || a === undefined || (typeof a === 'number' && isNaN(a));
  const bMissing = b === null || b === undefined || (typeof b === 'number' && isNaN(b));

  if (aMissing && bMissing) return 0;
  if (aMissing) return 1;
  if (bMissing) return -1;

  const cmp =
    typeof a === 'string' && typeof b === 'string'
      ? a.localeCompare(b, 'es', { sensitivity: 'base' })
      : Number(a) - Number(b);

  return direction === 'asc' ? cmp : -cmp;
}
