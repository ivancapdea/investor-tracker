import React, { useState } from 'react';
import { KeyRound } from 'lucide-react';
import { getAccessToken } from '../services/api';

interface AccessTokenFormProps {
  onSubmit: (token: string) => void;
}

export const AccessTokenForm: React.FC<AccessTokenFormProps> = ({ onSubmit }) => {
  const [token, setToken] = useState('');
  // Si ya había una clave guardada, el servidor la ha rechazado
  const [wasRejected] = useState(() => getAccessToken() !== '');

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        if (token.trim()) onSubmit(token);
      }}
      className="max-w-md mx-auto my-12 p-6 rounded-2xl bg-surface border border-zinc-800 shadow-2xl space-y-4"
    >
      <div className="flex items-center gap-3">
        <div className="flex items-center justify-center w-10 h-10 rounded-xl bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
          <KeyRound className="w-5 h-5" />
        </div>
        <div>
          <h2 className="text-base font-bold text-zinc-100">Clave de acceso</h2>
          <p className="text-xs text-zinc-400">
            Es el valor de APP_ACCESS_TOKEN en el archivo .env del servidor.
          </p>
        </div>
      </div>

      {wasRejected && <p className="text-xs text-rose-300">La clave guardada no es correcta.</p>}

      <input
        type="password"
        aria-label="Clave de acceso"
        autoComplete="current-password"
        value={token}
        onChange={(e) => setToken(e.target.value)}
        required
        className="field"
      />
      <button
        type="submit"
        className="btn-primary w-full justify-center"
      >
        Entrar
      </button>
    </form>
  );
};
