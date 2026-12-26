import React, { useEffect, useRef } from 'react';
import { Loader2, Newspaper } from 'lucide-react';
import { NewsLink } from './NewsLink';
import { describeFailure, describeRetry, getFeatured, isFirstLoad, momentOf } from './newsStatus';
import type { NewsState } from './useNews';

const MAX_ITEMS = 4;
const FOCUS = 'rounded-md focus-visible:outline-2 focus-visible:outline-emerald-400';

interface HighlightsCardProps extends NewsState {
  onSeeAll: () => void;
}

/** Primeras noticias que pueden afectar a la cartera, junto a los gráficos del resumen. */
export const HighlightsCard: React.FC<HighlightsCardProps> = ({
  news,
  hasFailed,
  retryAt,
  refresh,
  onSeeAll,
}) => {
  const featured = news ? getFeatured(news).slice(0, MAX_ITEMS) : [];
  const names = new Map(news?.sources.map((source) => [source.id, source.name]));
  const failure = describeFailure(news, hasFailed);

  // Las que no caben pasan a una segunda columna que no se ve: tampoco deben recibir el foco
  const listRef = useRef<HTMLUListElement>(null);
  const featuredIds = featured.map(({ item }) => item.id).join();
  useEffect(() => {
    const list = listRef.current;
    if (!list) return;
    const observer = new IntersectionObserver(
      (entries) => {
        for (const { target, isIntersecting } of entries) {
          (target as HTMLElement).inert = !isIntersecting;
        }
      },
      { root: list }
    );
    for (const item of list.children) observer.observe(item);
    return () => observer.disconnect();
  }, [featuredIds]);

  const failureNotice = failure && (
    <p role="status" className="text-xs text-amber-300">
      {failure}{' '}
      <button
        type="button"
        onClick={refresh}
        className={`py-1 font-medium underline hover:text-amber-200 cursor-pointer ${FOCUS}`}
      >
        Reintentar
      </button>
      {retryAt && ` · ${describeRetry(retryAt)}`}
    </p>
  );

  return (
    <section className="lg:col-span-3 xl:col-span-1 bg-surface border border-zinc-800 rounded-2xl p-5 xl:p-4 shadow-lg flex flex-col">
      <div className="flex items-center justify-between gap-2 mb-3">
        <div className="flex items-center gap-2.5">
          <div className="p-2 rounded-lg bg-cyan-500/10 text-cyan-400 border border-cyan-500/20">
            <Newspaper className="w-4 h-4" />
          </div>
          <div>
            <h3 className="text-sm sm:text-base font-bold text-zinc-100">Destacado</h3>
            <p className="text-2xs text-zinc-400">Noticias relevantes</p>
          </div>
        </div>
        <button
          type="button"
          onClick={onSeeAll}
          aria-label="Ver todas las noticias"
          className={`-mr-2 px-2 py-1 text-xs font-medium whitespace-nowrap text-zinc-300 hover:text-zinc-100 hover:bg-zinc-800 transition-colors cursor-pointer ${FOCUS}`}
        >
          Ver todas
        </button>
      </div>

      {/* En la fila de tres, el contenido no cuenta para la altura: la marcan los gráficos */}
      <div className="relative flex-1">
        <div className="xl:absolute xl:inset-0 flex flex-col gap-3">
          {featured.length > 0 ? (
            <>
              {failureNotice}
              <ul
                ref={listRef}
                className="flex-1 min-h-0 grid md:grid-cols-3 gap-4 xl:gap-3 xl:flex xl:flex-col xl:flex-wrap xl:content-start xl:overflow-clip xl:[overflow-clip-margin:4px]"
              >
                {featured.map(({ item, reasons }) => (
                  <li key={item.id} className="w-full min-w-0 max-xl:nth-4:hidden">
                    <NewsLink
                      href={item.url}
                      lang={item.lang}
                      className="min-h-6 text-sm leading-snug font-medium text-zinc-100 hover:text-emerald-300 line-clamp-3"
                    >
                      {item.title}
                    </NewsLink>
                    <p className="mt-1 text-2xs text-zinc-400 truncate">
                      {names.get(item.source)} ·{' '}
                      <time dateTime={item.published_at}>{momentOf(item.published_at)}</time>
                    </p>
                    <p className="text-2xs text-cyan-300 truncate">{reasons.join(' · ')}</p>
                  </li>
                ))}
              </ul>
            </>
          ) : (
            <div className="flex-1 min-h-24 flex flex-col items-center justify-center gap-2 text-center text-xs text-zinc-400 border border-dashed border-zinc-800 rounded-xl px-4">
              {isFirstLoad(news, hasFailed) ? (
                <p role="status" className="flex flex-col items-center gap-2">
                  <Loader2 className="w-5 h-5 animate-spin text-emerald-400" />
                  Descargando las noticias
                </p>
              ) : (
                (failureNotice ?? 'Nada importante en las últimas 72 horas')
              )}
            </div>
          )}
        </div>
      </div>
    </section>
  );
};
