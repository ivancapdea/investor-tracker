import { ArrowUpDown, ArrowUp, ArrowDown } from 'lucide-react';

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

  let cmp = 0;
  if (typeof a === 'string' && typeof b === 'string') {
    cmp = a.localeCompare(b, 'es', { sensitivity: 'base' });
  } else {
    cmp = Number(a) - Number(b);
  }

  return direction === 'asc' ? cmp : -cmp;
}

interface SortableHeaderProps<K extends string> {
  label: string;
  sortKey: K;
  currentSort: SortState<K> | null;
  onSort: (key: K) => void;
  align?: 'left' | 'right';
  paddingClass?: string;
  trackingClass?: string;
  className?: string;
}

export function SortableHeader<K extends string>({
  label,
  sortKey,
  currentSort,
  onSort,
  align = 'left',
  paddingClass = 'px-4',
  trackingClass = 'tracking-wider',
  className = '',
}: SortableHeaderProps<K>) {
  const isActive = currentSort?.key === sortKey;
  const direction = isActive ? currentSort.direction : null;

  return (
    <th className={`py-3 ${paddingClass} whitespace-nowrap ${align === 'right' ? 'text-right' : 'text-left'} ${className}`}>
      <button
        type="button"
        onClick={() => onSort(sortKey)}
        className={`inline-flex items-center gap-1 whitespace-nowrap uppercase ${trackingClass} font-semibold transition-colors cursor-pointer select-none group ${
          align === 'right' ? 'justify-end ml-auto' : 'justify-start'
        } ${isActive ? 'text-zinc-100' : 'text-zinc-400 hover:text-zinc-200'}`}
        title={
          !isActive
            ? `Ordenar por ${label} (descendente)`
            : direction === 'desc'
            ? `Ordenado descendente. Clic para ordenar ascendente`
            : `Ordenado ascendente. Clic para restablecer orden`
        }
      >
        <span>{label}</span>
        {!isActive && (
          <ArrowUpDown className="w-3 h-3 text-zinc-600 group-hover:text-zinc-400 transition-colors shrink-0" />
        )}
        {direction === 'desc' && (
          <ArrowDown className="w-3 h-3 text-emerald-400 shrink-0" />
        )}
        {direction === 'asc' && (
          <ArrowUp className="w-3 h-3 text-emerald-400 shrink-0" />
        )}
      </button>
    </th>
  );
}
