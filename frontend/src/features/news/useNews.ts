import { useCallback, useEffect, useRef, useState } from 'react';
import { getNews } from '../../services/api';
import type { NewsSource, NoticiasResponse } from '../../types/news';

// Mientras el servidor descarga noticias en segundo plano
const REFRESH_POLL_MS = 3000;
const FAILED_POLL_MS = 60 * 1000;
const IDLE_POLL_MS = 15 * 60 * 1000;

/** Momento en que el primer medio admitirá otra descarga. */
function getNextRetry(sources: NewsSource[]): string | null {
  return sources.flatMap((source) => source.retry_at ?? []).sort()[0] ?? null;
}

/** Noticias, al día mientras la página esté visible. Si una consulta falla, conserva las que había. */
export function useNews(isServerUp: boolean, onError: () => void) {
  const [news, setNews] = useState<NoticiasResponse | null>(null);
  const [hasFailed, setHasFailed] = useState(false);
  // Se ha pedido actualizar y ningún medio lo admite hasta esta hora
  const [retryAt, setRetryAt] = useState<string | null>(null);
  const lastLoadAt = useRef(0);
  const lastRequest = useRef(0);
  const shownRequest = useRef(0);

  const load = useCallback(
    async (force = false) => {
      const request = ++lastRequest.current;
      // Una respuesta que llega tarde no sustituye a la de una consulta posterior
      const isLate = () => request < shownRequest.current;
      lastLoadAt.current = Date.now();
      try {
        const response = await getNews(force);
        if (isLate()) return;
        shownRequest.current = request;
        setNews(response);
        setHasFailed(false);
        setRetryAt(force && !response.refreshing ? getNextRetry(response.sources) : null);
      } catch {
        if (isLate()) return;
        shownRequest.current = request;
        setHasFailed(true);
        onError();
      }
    },
    [onError]
  );

  // Al abrir la app y al recuperar la conexión
  useEffect(() => {
    if (!isServerUp) return;
    const timer = setTimeout(() => load());
    return () => clearTimeout(timer);
  }, [isServerUp, load]);

  const isRefreshing = !!news?.refreshing && !hasFailed;
  useEffect(() => {
    if (!isServerUp) return;
    let delay = IDLE_POLL_MS;
    if (isRefreshing) delay = REFRESH_POLL_MS;
    if (hasFailed) delay = FAILED_POLL_MS;
    // Se mira cada segundo para actualizar en el acto al volver a la página o despertar el equipo
    const timer = setInterval(() => {
      if (!document.hidden && Date.now() - lastLoadAt.current >= delay) load();
    }, 1000);
    return () => clearInterval(timer);
  }, [isServerUp, isRefreshing, hasFailed, load]);

  useEffect(() => {
    if (!retryAt) return;
    const timer = setTimeout(() => setRetryAt(null), Date.parse(retryAt) - Date.now());
    return () => clearTimeout(timer);
  }, [retryAt]);

  const refresh = useCallback(() => load(true), [load]);

  // Si el servidor no responde, ya lo avisa la carga de la cartera
  return { news, hasFailed: hasFailed && isServerUp, isRefreshing, retryAt, refresh };
}

export type NewsState = ReturnType<typeof useNews>;
