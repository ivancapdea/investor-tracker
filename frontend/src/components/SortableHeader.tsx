import { ArrowDown, ArrowUp, ArrowUpDown } from 'lucide-react';
import type { SortState } from '../utils/sorting';

interface SortableHeaderProps {
  label: string;
  sortKey: string;
  currentSort: SortState<string> | null;
  onSort: (key: string) => void;
  align?: 'left' | 'right';
  className?: string;
}

export function SortableHeader({
  label,
  sortKey,
  currentSort,
  onSort,
  align = 'left',
  className = '',
}: SortableHeaderProps) {
  const direction = currentSort?.key === sortKey ? currentSort.direction : null;
  const Icon = direction === 'desc' ? ArrowDown : direction === 'asc' ? ArrowUp : ArrowUpDown;

  return (
    <th
      aria-sort={direction === 'desc' ? 'descending' : direction === 'asc' ? 'ascending' : undefined}
      className={`py-3 whitespace-nowrap ${align === 'right' ? 'text-right' : 'text-left'} ${className}`}
    >
      <button
        type="button"
        onClick={() => onSort(sortKey)}
        className={`inline-flex items-center gap-1 uppercase tracking-wide font-semibold transition-colors cursor-pointer select-none group/sort ${
          direction ? 'text-zinc-100' : 'text-zinc-400 hover:text-zinc-200'
        }`}
        title={
          direction === 'desc'
            ? 'Orden descendente. Clic para ordenar ascendente'
            : direction === 'asc'
            ? 'Orden ascendente. Clic para volver al orden original'
            : `Ordenar por ${label}`
        }
      >
        {label}
        <Icon
          className={`w-3 h-3 shrink-0 ${
            direction ? 'text-emerald-400' : 'text-zinc-600 group-hover/sort:text-zinc-400'
          }`}
        />
      </button>
    </th>
  );
}
