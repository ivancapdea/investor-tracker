import { useEffect, useState, type MouseEvent, type ReactNode } from 'react';
import { FlaskConical } from 'lucide-react';

/** Avisa de que los datos son inventados y de que las noticias no llevan a ninguna parte. */
export function DemoFrame({ children }: { children: ReactNode }) {
  const [clicks, setClicks] = useState(0);
  useEffect(() => {
    if (!clicks) return;
    const timer = setTimeout(() => setClicks(0), 4000);
    return () => clearTimeout(timer);
  }, [clicks]);

  const stopFakeLinks = (e: MouseEvent) => {
    if (!(e.target as Element).closest('a[href^="https://example.com"]')) return;
    e.preventDefault();
    setClicks((n) => n + 1);
  };

  return (
    <div onClickCapture={stopFakeLinks} onAuxClickCapture={stopFakeLinks}>
      <p className="flex items-center justify-center gap-2 bg-emerald-950 px-4 py-2 text-center text-xs text-emerald-200">
        <FlaskConical className="h-4 w-4 shrink-0" aria-hidden />
        <span>
          <strong>Demo con datos inventados.</strong> Prueba lo que quieras: nada sale de tu navegador y al recargar vuelve
          al principio.
        </span>
      </p>
      {children}
      <div role="status" className="pointer-events-none fixed inset-x-4 bottom-4 z-50 flex justify-center">
        {clicks > 0 && (
          <p className="rounded-lg border border-zinc-700 bg-zinc-800 px-4 py-2 text-sm text-zinc-100 shadow-xl">
            Esta noticia es inventada: en la aplicación real se abre en su medio.
          </p>
        )}
      </div>
    </div>
  );
}
