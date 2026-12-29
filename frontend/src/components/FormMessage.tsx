import { useEffect, useRef, type ReactNode } from 'react';
import { AlertCircle, CheckCircle2 } from 'lucide-react';

const KINDS = {
  error: {
    icon: AlertCircle,
    box: 'bg-rose-950/40 border-rose-900/60 text-rose-300',
    iconColor: 'text-rose-400',
  },
  success: {
    icon: CheckCircle2,
    box: 'bg-emerald-950/40 border-emerald-900/60 text-emerald-300',
    iconColor: 'text-emerald-400',
  },
};

interface FormMessageProps {
  kind: keyof typeof KINDS;
  className?: string;
  children: ReactNode;
}

/** Resultado de guardar un formulario. Los lectores de pantalla lo leen en cuanto aparece. */
export function FormMessage({ kind, className = '', children }: FormMessageProps) {
  const { icon: Icon, box, iconColor } = KINDS[kind];
  const message = useRef<HTMLDivElement>(null);
  // Sale arriba y el botón de guardar está abajo: en un formulario largo no se vería
  useEffect(() => {
    // Sin devolverlo: hay navegadores en los que da una promesa y React la tomaría por la limpieza
    message.current!.scrollIntoView({ block: 'nearest' });
  }, [children]);
  return (
    <div
      ref={message}
      role={kind === 'error' ? 'alert' : 'status'}
      className={`p-3 border rounded-xl flex items-start gap-2.5 text-xs ${box} ${className}`}
    >
      <Icon className={`w-4 h-4 shrink-0 mt-0.5 ${iconColor}`} />
      <div>{children}</div>
    </div>
  );
}
