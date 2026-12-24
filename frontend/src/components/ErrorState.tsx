import React from 'react';
import { ServerCrash, RefreshCw, CheckCircle2 } from 'lucide-react';

interface ErrorStateProps {
  message: string;
  onRetry: () => void;
  isRetrying: boolean;
}

export const ErrorState: React.FC<ErrorStateProps> = ({
  message,
  onRetry,
  isRetrying,
}) => {
  return (
    <div className="max-w-2xl mx-auto my-12 p-6 sm:p-8 rounded-2xl bg-surface border border-rose-900/40 shadow-2xl backdrop-blur-sm">
      <div className="flex flex-col sm:flex-row items-start sm:items-center gap-4">
        <div className="flex items-center justify-center w-12 h-12 rounded-xl bg-rose-950/60 border border-rose-800/60 text-rose-400 shrink-0">
          <ServerCrash className="w-6 h-6" />
        </div>
        <div className="flex-1">
          <h2 className="text-lg font-semibold text-zinc-100">
            No se pudieron cargar los datos
          </h2>
          <p className="text-sm text-zinc-400 mt-1">
            {message || 'El servidor no responde o ha rechazado la conexión.'}
          </p>
        </div>
      </div>

      {/* Sugerencias de diagnóstico */}
      <ul className="mt-6 p-4 rounded-xl bg-zinc-950/80 border border-zinc-800/80 text-xs text-zinc-400 space-y-1.5">
        <li className="flex items-center gap-1.5">
          <CheckCircle2 className="w-3.5 h-3.5 text-zinc-500 shrink-0" />
          <span>Para reiniciar la aplicación, ejecuta <code>detener_app.bat</code> y después <code>iniciar_app.vbs</code>.</span>
        </li>
        <li className="flex items-center gap-1.5">
          <CheckCircle2 className="w-3.5 h-3.5 text-zinc-500 shrink-0" />
          <span>Si no arranca, el motivo aparece en <code>servidor.log</code>, en la carpeta de la aplicación.</span>
        </li>
      </ul>

      {/* Botón de reintento */}
      <div className="mt-6 flex justify-end">
        <button
          onClick={onRetry}
          disabled={isRetrying}
          className="inline-flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-medium bg-emerald-600 hover:bg-emerald-500 active:bg-emerald-700 text-white transition-colors cursor-pointer shadow-md disabled:opacity-50"
        >
          <RefreshCw className={`w-4 h-4 ${isRetrying ? 'animate-spin' : ''}`} />
          <span>{isRetrying ? 'Reintentando...' : 'Reintentar conexión'}</span>
        </button>
      </div>
    </div>
  );
};
