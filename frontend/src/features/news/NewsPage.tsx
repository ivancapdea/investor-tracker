import React, { useState } from 'react';
import { Loader2, RefreshCw } from 'lucide-react';
import type { NewsCategory, NewsItem, NewsSource } from '../../types/news';
import { NewsLink } from './NewsLink';
import {
  describeFailure,
  describeRetry,
  getFeatured,
  isFirstLoad,
  momentOf,
  type FeaturedItem,
} from './newsStatus';
import { SourcesPanel } from './SourcesPanel';
import type { NewsState } from './useNews';

const FILTERS: { category: NewsCategory | null; label: string; empty: string }[] = [
  { category: null, label: 'Todas', empty: 'No hay noticias en este período' },
  {
    category: 'cripto',
    label: 'Criptomonedas',
    empty: 'No hay noticias de criptomonedas en este período',
  },
  {
    category: 'economia',
    label: 'Economía y política',
    empty: 'No hay noticias de economía y política en este período',
  },
  { category: 'bolsa', label: 'Bolsa', empty: 'No hay noticias de bolsa en este período' },
  { category: 'cs2', label: 'CS2', empty: 'No hay noticias de CS2 en este período' },
];

// La app no lee nada de X: solo se enlazan
const X_ACCOUNTS = ['RaCSGO', 'gabefollower', 'cantryde', 'anomalyxd'];

const CARD = 'p-4 sm:p-5 rounded-2xl bg-surface border border-zinc-800 shadow-lg';
const HEADING = 'text-sm sm:text-base font-bold text-zinc-100';
const FOCUS = 'focus-visible:outline-2 focus-visible:outline-emerald-400';
const TITLE_LINK = 'inline-block py-0.5 text-sm font-medium text-zinc-100 hover:text-emerald-300';

const describeDown = ({ name, last_success_at }: NewsSource) =>
  `${name} (${last_success_at ? `última respuesta ${momentOf(last_success_at)}` : 'aún no ha respondido'})`;

interface NewsListProps {
  names: Map<string, string>;
}

const Byline: React.FC<NewsListProps & { item: NewsItem }> = ({ item, names }) => (
  <p className="text-xs text-zinc-400">
    {names.get(item.source)} ·{' '}
    <time dateTime={item.published_at}>{momentOf(item.published_at)}</time>
  </p>
);

/** Noticias elegidas por el servidor, con el motivo de cada una. */
const FeaturedList: React.FC<NewsListProps & { title: string; featured: FeaturedItem[] }> = ({
  title,
  featured,
  names,
}) =>
  featured.length > 0 && (
    <section className={CARD}>
      <h3 className={`mb-3 ${HEADING}`}>{title}</h3>
      <ul className="grid md:grid-cols-2 xl:grid-cols-3 gap-x-10 gap-y-5">
        {featured.map(({ item, reasons }) => (
          <li key={item.id} className="min-w-0">
            <NewsLink href={item.url} lang={item.lang} className={TITLE_LINK}>
              {item.title}
            </NewsLink>
            <Byline item={item} names={names} />
            <p className="mt-0.5 text-xs text-cyan-300">{reasons.join(' · ')}</p>
          </li>
        ))}
      </ul>
    </section>
  );

/** Noticias de los medios consultados: primero las que pueden afectar a la cartera y después todas. */
export const NewsPage: React.FC<NewsState> = ({ news, hasFailed, isRefreshing, retryAt, refresh }) => {
  const [category, setCategory] = useState<NewsCategory | null>(null);
  const { empty } = FILTERS.find((filter) => filter.category === category)!;

  const isShown = (item: NewsItem) => category === null || item.category === category;
  const items = (news?.items ?? []).filter(isShown);
  const featured = news ? getFeatured(news).filter(({ item }) => isShown(item)) : [];
  const names = new Map(news?.sources.map((source) => [source.id, source.name]));

  const failure = describeFailure(news, hasFailed);
  const down = (news?.sources ?? []).filter((source) => source.status === 'down');
  const withoutContent = (news?.sources ?? []).filter((source) => source.status === 'empty');
  const status = [
    news?.updated_at && `Actualizado ${momentOf(news.updated_at)}`,
    retryAt && describeRetry(retryAt),
  ].filter(Boolean);

  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between gap-4">
        <div>
          <h2 className="text-lg sm:text-xl font-extrabold text-zinc-100">Noticias</h2>
          <p role="status" className="min-h-4 text-xs text-zinc-400">
            {status.join(' · ')}
          </p>
        </div>
        <button
          type="button"
          onClick={refresh}
          aria-label={isRefreshing ? 'Actualizando noticias' : 'Actualizar noticias'}
          className={`inline-flex items-center gap-2 px-3 py-2 rounded-lg text-xs sm:text-sm font-medium whitespace-nowrap border border-zinc-800 bg-surface text-zinc-300 hover:bg-surface-hover hover:text-zinc-100 transition-colors cursor-pointer ${FOCUS}`}
        >
          <RefreshCw className={`w-4 h-4 ${isRefreshing ? 'animate-spin text-emerald-400' : ''}`} />
          {isRefreshing ? 'Actualizando...' : 'Actualizar'}
        </button>
      </div>

      {(failure || down.length > 0 || withoutContent.length > 0) && !isFirstLoad(news, hasFailed) && (
        <div
          role="status"
          className="p-3 rounded-lg bg-amber-950/20 border border-amber-800/40 text-amber-300 text-xs flex items-center justify-between gap-3"
        >
          {failure ? (
            <>
              <span>{failure}</span>
              <button
                type="button"
                onClick={refresh}
                className={`px-2.5 py-1 rounded bg-amber-900/40 hover:bg-amber-900/70 text-amber-200 font-medium transition-colors cursor-pointer ${FOCUS}`}
              >
                Reintentar
              </button>
            </>
          ) : (
            <div className="space-y-1">
              {down.length > 0 && <p>No responden: {down.map(describeDown).join(', ')}</p>}
              {withoutContent.length > 0 && (
                <p>Sin contenido: {withoutContent.map((source) => source.name).join(', ')}</p>
              )}
            </div>
          )}
        </div>
      )}

      <div role="group" aria-label="Filtrar por categoría" className="flex flex-wrap gap-2">
        {FILTERS.map((filter) => (
          <button
            key={filter.label}
            type="button"
            aria-pressed={filter.category === category}
            onClick={() => setCategory(filter.category)}
            className={`px-3 py-1.5 rounded-lg border text-xs sm:text-sm transition-colors cursor-pointer ${FOCUS} ${
              filter.category === category
                ? 'bg-zinc-800 border-zinc-700/80 text-white font-semibold'
                : 'border-zinc-800 text-zinc-400 font-medium hover:text-zinc-200 hover:bg-zinc-800/40'
            }`}
          >
            {filter.label}
          </button>
        ))}
      </div>

      {category === 'cs2' && (
        <div className="flex flex-wrap items-center gap-x-4 text-xs text-zinc-400">
          Cuentas de la comunidad en X
          {X_ACCOUNTS.map((account) => (
            <NewsLink
              key={account}
              href={`https://x.com/${account}`}
              className="py-1 font-medium text-cyan-300 hover:text-cyan-200"
            >
              {`@${account}`}
            </NewsLink>
          ))}
        </div>
      )}

      {isFirstLoad(news, hasFailed) && (
        <div
          role="status"
          className={`h-80 flex flex-col items-center justify-center gap-3 text-center text-sm text-zinc-400 ${CARD}`}
        >
          <Loader2 className="w-5 h-5 animate-spin text-emerald-400" />
          Descargando las noticias
        </div>
      )}

      <FeaturedList
        title="Destacadas"
        featured={featured.filter(({ level }) => level === 'destacada')}
        names={names}
      />
      <FeaturedList
        title="Otras relevantes"
        featured={featured.filter(({ level }) => level === 'secundaria')}
        names={names}
      />

      {news && news.items.length > 0 && news.featured.length === 0 && (
        <p className={`text-sm text-zinc-400 ${CARD}`}>Nada importante en las últimas 72 horas</p>
      )}

      {items.length > 0 && (
        <section className={CARD}>
          <h3 className={`mb-3 ${HEADING}`}>Todas las noticias</h3>
          <ul className="divide-y divide-zinc-800/60 border-t border-zinc-800/60">
            {items.map((item) => (
              <li
                key={item.id}
                className="py-2 md:flex md:items-baseline md:justify-between md:gap-10"
              >
                <NewsLink href={item.url} lang={item.lang} className={TITLE_LINK}>
                  {item.title}
                </NewsLink>
                <div className="md:shrink-0 md:text-right">
                  <Byline item={item} names={names} />
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}
      {items.length === 0 && (!failure || !!news?.items.length) && !isFirstLoad(news, hasFailed) && (
        <p className={`text-sm text-zinc-400 ${CARD}`}>{empty}</p>
      )}

      {news && <SourcesPanel sources={news.sources} />}
    </div>
  );
};
