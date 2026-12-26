import React from 'react';
import { formatMaskedPercentage, privacyClass } from '../utils/formatters';

// Hueco a cada lado de la barra para que quepa su porcentaje
const LABEL_PX = 72;

interface DivergingBarProps {
  pct: number;
  /** Mayor bajada y mayor subida del grupo, en positivo: todas sus barras comparten escala. */
  lowest: number;
  highest: number;
  /** Cuánto sobresale la línea del cero, para que sea continua entre filas. */
  zeroLineClass: string;
  isAnonymized: boolean;
}

/** Porcentaje como barra a la izquierda o a la derecha de una línea del cero. */
export const DivergingBar: React.FC<DivergingBarProps> = ({
  pct,
  lowest,
  highest,
  zeroLineClass,
  isAnonymized,
}) => {
  const range = highest + lowest;
  const zero = range > 0 ? (lowest / range) * 100 : 0;
  const isUp = pct >= 0;
  const width = range > 0 ? `max(2px, ${(Math.abs(pct) / range) * 100}%)` : '2px';
  const side = isUp ? 'left' : 'right';
  const start = isUp ? zero : 100 - zero;

  return (
    <span
      className="relative block h-3.5"
      style={{
        marginLeft: lowest > 0 ? LABEL_PX : 0,
        marginRight: highest > 0 || range === 0 ? LABEL_PX : 0,
      }}
    >
      <span className={`absolute w-px bg-zinc-700 ${zeroLineClass}`} style={{ left: `${zero}%` }} />
      <span
        className={`absolute inset-y-0 ${isUp ? 'bg-emerald-500 rounded-r' : 'bg-rose-500 rounded-l'}`}
        style={{ [side]: `${start}%`, width }}
      />
      <span
        className={`absolute top-1/2 -translate-y-1/2 px-1.5 text-xs text-zinc-300 whitespace-nowrap ${privacyClass(isAnonymized)}`}
        style={{ [side]: `calc(${start}% + ${width})` }}
      >
        {formatMaskedPercentage(pct, isAnonymized)}
      </span>
    </span>
  );
};
