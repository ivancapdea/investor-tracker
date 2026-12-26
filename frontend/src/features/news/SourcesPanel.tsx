import React from 'react';
import type { NewsSource } from '../../types/news';
import { momentOf } from './newsStatus';

function describeStatus({ status, count }: NewsSource): string {
  switch (status) {
    case 'ok':
      return count === 1 ? '1 noticia' : `${count} noticias`;
    case 'quiet':
      return 'sin novedades';
    case 'empty':
      return 'sin contenido';
    case 'down':
      return 'no responde';
    case 'pending':
      return 'sin consultar todavía';
  }
}

/** Medios consultados, cómo ha respondido cada uno y cuándo. */
export const SourcesPanel: React.FC<{ sources: NewsSource[] }> = ({ sources }) => (
  <details className="rounded-2xl bg-surface border border-zinc-800 shadow-lg">
    <summary className="p-4 sm:px-5 rounded-2xl text-sm sm:text-base font-bold text-zinc-100 cursor-pointer focus-visible:outline-2 focus-visible:outline-emerald-400">
      Fuentes
    </summary>
    <ul className="grid md:grid-cols-2 gap-x-10 px-4 sm:px-5 pb-4 sm:pb-5">
      {sources.map((source) => (
        <li
          key={source.id}
          className="flex items-baseline justify-between gap-4 py-2 border-t border-zinc-800/60 text-xs"
        >
          <span className="text-zinc-200">
            {source.name}
            {source.official && <span className="text-zinc-400"> · oficial</span>}
          </span>
          <span className="text-right text-zinc-400">
            <span className={source.status === 'down' ? 'text-amber-300' : ''}>
              {describeStatus(source)}
            </span>
            {source.last_success_at && (
              <span className="block text-2xs">
                Última respuesta {momentOf(source.last_success_at)}
              </span>
            )}
          </span>
        </li>
      ))}
    </ul>
  </details>
);
