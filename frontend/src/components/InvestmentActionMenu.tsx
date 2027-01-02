import React, { useRef, useState } from 'react';
import * as Popover from '@radix-ui/react-popover';
import { MoreVertical, ArrowLeftRight, ArrowUpRight, Bell, Edit3, Trash2 } from 'lucide-react';

interface InvestmentActionMenuProps {
  /** Vender, editar y eliminar son de una sola compra: no se ofrecen si no se sabe cuál. */
  onSell?: () => void;
  onEdit?: () => void;
  onCreateAlert: () => void;
  onMove?: () => void;
  onDelete?: () => void;
  itemName: string;
}

export const InvestmentActionMenu: React.FC<InvestmentActionMenuProps> = ({
  onSell,
  onEdit,
  onCreateAlert,
  onMove,
  onDelete,
  itemName,
}) => {
  const [open, setOpen] = useState(false);

  const trigger = useRef<HTMLButtonElement>(null);

  // El foco queda en el botón del menú: ahí vuelve al cerrar la ventana que se abra
  const run = (action: () => void) => {
    trigger.current?.focus();
    setOpen(false);
    action();
  };

  const confirmDelete = (onDelete: () => void) => {
    if (
      window.confirm(
        `¿Eliminar la compra de "${itemName}"?\n\nDejará de contar en la cartera, como si no se hubiera hecho; no registra una venta. Podrás restaurarla desde la papelera durante 30 días.`
      )
    ) {
      onDelete();
    }
  };

  return (
    <Popover.Root open={open} onOpenChange={setOpen}>
      <Popover.Trigger asChild>
        <button
          ref={trigger}
          type="button"
          aria-label={`Opciones de ${itemName}`}
          className="p-1.5 rounded-lg text-zinc-400 hover:text-zinc-100 hover:bg-zinc-800 transition-colors focus:outline-none focus:ring-2 focus:ring-emerald-500/40"
        >
          <MoreVertical className="w-4 h-4" />
        </button>
      </Popover.Trigger>

      <Popover.Portal>
        <Popover.Content
          side="bottom"
          align="end"
          sideOffset={4}
          collisionPadding={12}
          className="bg-zinc-900 border border-zinc-800 rounded-xl shadow-2xl p-1.5 min-w-[160px] z-50 text-xs text-zinc-200 animate-in fade-in-0 zoom-in-95 data-[state=closed]:animate-out data-[state=closed]:fade-out-0"
        >
          <div className="space-y-1">
            {onSell && (
              <button
                type="button"
                onClick={() => run(onSell)}
                className="w-full flex items-center gap-2 px-2.5 py-1.5 rounded-lg text-left text-xs font-medium text-emerald-400 hover:text-emerald-300 hover:bg-emerald-950/40 transition-colors"
              >
                <ArrowUpRight className="w-3.5 h-3.5 shrink-0" />
                <span>Registrar venta</span>
              </button>
            )}

            {onMove && (
              <button
                type="button"
                onClick={() => run(onMove)}
                className="w-full flex items-center gap-2 px-2.5 py-1.5 rounded-lg text-left text-xs font-medium text-zinc-300 hover:text-zinc-100 hover:bg-zinc-800/70 transition-colors"
              >
                <ArrowLeftRight className="w-3.5 h-3.5 shrink-0 text-sky-400" />
                <span>Mover de cuenta</span>
              </button>
            )}

            {onEdit && (
              <button
                type="button"
                onClick={() => run(onEdit)}
                className="w-full flex items-center gap-2 px-2.5 py-1.5 rounded-lg text-left text-xs font-medium text-zinc-300 hover:text-zinc-100 hover:bg-zinc-800/70 transition-colors"
              >
                <Edit3 className="w-3.5 h-3.5 shrink-0 text-emerald-400" />
                <span>Editar posición</span>
              </button>
            )}

            <button
              type="button"
              onClick={() => run(onCreateAlert)}
              className="w-full flex items-center gap-2 px-2.5 py-1.5 rounded-lg text-left text-xs font-medium text-zinc-300 hover:text-zinc-100 hover:bg-zinc-800/70 transition-colors"
            >
              <Bell className="w-3.5 h-3.5 shrink-0 text-amber-400" />
              <span>Crear alerta</span>
            </button>

            {onDelete && (
              <>
                <div className="h-px bg-zinc-800 my-1" />

                <button
                  type="button"
                  onClick={() => run(() => confirmDelete(onDelete))}
                  className="w-full flex items-center gap-2 px-2.5 py-1.5 rounded-lg text-left text-xs font-medium text-rose-400 hover:text-rose-300 hover:bg-rose-950/40 transition-colors"
                >
                  <Trash2 className="w-3.5 h-3.5 shrink-0" />
                  <span>Eliminar</span>
                </button>
              </>
            )}
          </div>
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
};
