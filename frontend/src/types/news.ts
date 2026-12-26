export type NewsCategory = 'cripto' | 'economia' | 'bolsa' | 'cs2';

export interface NewsItem {
  id: string;
  source: string;
  category: NewsCategory;
  title: string;
  url: string;
  lang: string;
  published_at: string;
}

/** Noticia que puede afectar a la cartera; el resto de sus datos están en items. */
export interface FeaturedNews {
  item_id: string;
  level: 'destacada' | 'secundaria';
  score: number;
  event: string;
  reasons: string[];
}

export interface NewsSource {
  id: string;
  name: string;
  category: NewsCategory;
  official: boolean;
  /** quiet: responde, pero sin noticias recientes; empty: responde sin ninguna noticia. */
  status: 'pending' | 'down' | 'empty' | 'ok' | 'quiet';
  count: number;
  last_success_at: string | null;
  /** Hasta entonces no admite otra descarga; null si ya la admite. */
  retry_at: string | null;
}

export interface NoticiasResponse {
  /** True mientras el servidor descarga noticias en segundo plano. */
  refreshing: boolean;
  updated_at: string | null;
  featured: FeaturedNews[];
  items: NewsItem[];
  sources: NewsSource[];
}
