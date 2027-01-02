import { useEffect, useId, useLayoutEffect, useRef, type ReactNode } from 'react';
import { X, type LucideIcon } from 'lucide-react';

const TONES = {
  emerald: 'bg-emerald-500/10 text-emerald-400 border-emerald-500/20',
  cyan: 'bg-cyan-500/10 text-cyan-300 border-cyan-500/20',
  amber: 'bg-amber-500/10 text-amber-400 border-amber-500/20',
  zinc: 'bg-zinc-800 text-zinc-300 border-zinc-700',
};
const WIDTHS = { md: 'max-w-md', lg: 'max-w-lg', xl: 'max-w-xl' };

interface ModalProps {
  title: string;
  subtitle: string;
  icon: LucideIcon;
  tone?: keyof typeof TONES;
  size?: keyof typeof WIDTHS;
  /** Guardando: no se puede cerrar hasta que termine. */
  isBusy?: boolean;
  onClose: () => void;
  /** El primer campo para escribir lleva data-autofocus. */
  children: ReactNode;
}

/**
 * Ventana común. Es un <dialog> del navegador: mientras está abierta no se puede llegar con el
 * teclado a lo que queda detrás, y al cerrarla el foco vuelve a donde estaba.
 */
export function Modal({
  title,
  subtitle,
  icon: Icon,
  tone = 'emerald',
  size = 'lg',
  isBusy = false,
  onClose,
  children,
}: ModalProps) {
  const dialog = useRef<HTMLDialogElement>(null);
  const pressedOutside = useRef(false);
  const titleId = useId();
  const subtitleId = useId();

  useLayoutEffect(() => {
    const element = dialog.current!;
    element.showModal();
    // En una pantalla táctil, entrar en un campo abriría el teclado antes de ver la ventana
    const field = window.matchMedia('(pointer: fine)').matches
      ? element.querySelector<HTMLElement>('[data-autofocus]')
      : null;
    (field ?? element).focus();
    return () => element.close();
  }, []);

  const requestClose = () => {
    if (!isBusy) onClose();
  };

  // El botón Atrás del móvil también pide cerrar, sin pasar por Escape
  useEffect(() => {
    const element = dialog.current!;
    const handleCancel = (e: Event) => {
      if (e.target !== element) return;
      e.preventDefault();
      requestClose();
    };
    // Si se repite, el navegador la cierra sin preguntar: se vuelve a abrir y decide requestClose
    const handleForcedClose = () => {
      if (element.open || !element.isConnected) return; // también avisa al quitarla de la página
      element.showModal();
      requestClose();
    };
    element.addEventListener('cancel', handleCancel);
    element.addEventListener('close', handleForcedClose);
    return () => {
      element.removeEventListener('cancel', handleCancel);
      element.removeEventListener('close', handleForcedClose);
    };
  });

  return (
    <dialog
      ref={dialog}
      tabIndex={-1}
      aria-labelledby={titleId}
      aria-describedby={subtitleId}
      className="fixed inset-0 z-50 w-full h-full max-w-none max-h-none open:flex items-center justify-center p-4 bg-black/75 backdrop:bg-transparent backdrop-blur-sm text-zinc-100 outline-none"
      onKeyDown={(e) => {
        if (e.key !== 'Escape') return;
        e.preventDefault(); // si no, el navegador la cerraría también mientras guarda
        requestClose();
      }}
      // Solo si se pulsa y se suelta fuera: seleccionar un texto y soltar fuera no la cierra
      onPointerDown={(e) => {
        pressedOutside.current = e.target === e.currentTarget;
      }}
      onClick={(e) => {
        if (e.target === e.currentTarget && pressedOutside.current) requestClose();
      }}
    >
      <div
        className={`relative w-full ${WIDTHS[size]} rounded-2xl bg-zinc-900 border border-zinc-800 shadow-2xl overflow-hidden flex flex-col max-h-[90vh]`}
      >
        <div className="flex items-center justify-between gap-3 px-6 py-4 border-b border-zinc-800 bg-zinc-950/60">
          <div className="flex items-center gap-2.5">
            <div
              className={`flex items-center justify-center w-8 h-8 shrink-0 rounded-lg border ${TONES[tone]}`}
            >
              <Icon className="w-4 h-4" />
            </div>
            <div>
              <h2 id={titleId} className="text-base font-bold text-zinc-100">
                {title}
              </h2>
              <p id={subtitleId} className="text-xs text-zinc-400">
                {subtitle}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={requestClose}
            disabled={isBusy}
            aria-label="Cerrar"
            className="p-1.5 text-zinc-400 hover:text-zinc-200 hover:bg-zinc-800 rounded-lg transition-colors cursor-pointer disabled:opacity-50"
          >
            <X className="w-5 h-5" />
          </button>
        </div>
        {children}
      </div>
    </dialog>
  );
}
