import React from 'react';
import { Bell } from 'lucide-react';

interface AlertsButtonProps {
  unread: number;
  onClick: () => void;
}

/** Abre el panel de alertas e indica cuántos avisos hay sin leer. */
export const AlertsButton: React.FC<AlertsButtonProps> = ({ unread, onClick }) => (
  <button
    type="button"
    onClick={onClick}
    aria-label={
      unread === 0 ? 'Alertas de precio' : `Alertas de precio: ${unread} sin leer`
    }
    className={`inline-flex items-center gap-2 self-start sm:self-auto px-3 py-2 rounded-lg border text-xs sm:text-sm font-medium whitespace-nowrap transition-colors cursor-pointer ${
      unread > 0
        ? 'border-amber-500/40 bg-amber-500/10 text-amber-200 hover:bg-amber-500/20'
        : 'border-zinc-800 bg-surface text-zinc-300 hover:bg-surface-hover hover:text-zinc-100'
    }`}
  >
    <Bell className={`w-4 h-4 ${unread > 0 ? 'text-amber-400' : 'text-zinc-400'}`} />
    Alertas
    {unread > 0 && (
      <span className="px-1.5 py-px rounded-full bg-amber-500 text-2xs font-bold text-zinc-950 tabular-nums">
        {unread}
      </span>
    )}
  </button>
);
