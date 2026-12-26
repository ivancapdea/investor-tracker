import type { FeaturedNews, NewsItem, NoticiasResponse } from '../../types/news';
import { formatMoment } from '../../utils/formatters';

export const momentOf = (iso: string) => formatMoment(new Date(iso));

/** Aviso de que ningún medio admite otra descarga hasta esa hora. */
export const describeRetry = (retryAt: string) =>
  `Se podrá actualizar ${momentOf(retryAt).replace('hoy ', '')}`;

/** Todavía no hay nada que enseñar, pero puede llegar. */
export function isFirstLoad(news: NoticiasResponse | null, hasFailed: boolean): boolean {
  if (hasFailed) return false;
  return !news || (news.refreshing && news.items.length === 0);
}

/** Fallo que afecta a todas las noticias; null si no lo hay. Los de un medio suelto van aparte. */
export function describeFailure(news: NoticiasResponse | null, hasFailed: boolean): string | null {
  if (hasFailed) return 'No se pudieron cargar las noticias';
  if (!news || isFirstLoad(news, hasFailed)) return null;
  if (news.sources.some((source) => source.status !== 'down')) return null;
  if (news.items.length === 0 || !news.updated_at) {
    return 'No se pudieron descargar las noticias. Comprueba tu conexión a internet';
  }
  const moment = `de ${momentOf(news.updated_at)}`.replace('de el ', 'del ');
  return `Sin conexión con los medios. Noticias ${moment}`;
}

export interface FeaturedItem extends Pick<FeaturedNews, 'level' | 'reasons'> {
  item: NewsItem;
}

/** Noticias destacadas y secundarias con todos sus datos, en el orden del servidor. */
export function getFeatured({ featured, items }: NoticiasResponse): FeaturedItem[] {
  const byId = new Map(items.map((item) => [item.id, item]));
  return featured.flatMap(({ item_id, level, reasons }) => {
    const item = byId.get(item_id);
    return item ? [{ item, level, reasons }] : [];
  });
}
