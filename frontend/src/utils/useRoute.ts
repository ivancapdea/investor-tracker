import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';

/** Activo de la cartera, identificado como en el servidor. */
export interface AssetRef {
  type: 'crypto' | 'skin';
  key: string;
}

interface Route {
  /** Activo cuya ficha está abierta. */
  asset: AssetRef | null;
  /** Noticias, o una ficha abierta desde ella. */
  isNews: boolean;
}

/** Lo que se anota en las entradas del historial que crea la app. */
interface EntryState {
  /** La entrada anterior es de la app: se puede volver con Atrás. */
  fromList: true;
  fromNews?: boolean;
}

const NEWS_HASH = '#/noticias';
const ASSET_HASH = /^#\/activo\/(crypto|skin)\/(.+)$/;
const listUrl = () => window.location.pathname + window.location.search;

function readAsset(): AssetRef | null {
  const match = ASSET_HASH.exec(window.location.hash);
  if (!match) return null;
  try {
    return { type: match[1] as AssetRef['type'], key: decodeURIComponent(match[2]) };
  } catch {
    return null; // dirección mal escrita
  }
}

function readRoute(): Route {
  const asset = readAsset();
  return {
    asset,
    isNews: asset ? !!window.history.state?.fromNews : window.location.hash === NEWS_HASH,
  };
}

const viewOf = ({ asset, isNews }: Route) => (asset ? 'asset' : isNews ? 'news' : 'list');

/**
 * Ficha de activo o Noticias, guardadas en la dirección: así funcionan el botón Atrás, también el
 * del móvil, y recargar la página. Al volver se recupera el mismo punto de la lista.
 */
export function useRoute() {
  const [route, setRoute] = useState(readRoute);
  const shownRoute = useRef(route);
  const scroll = useRef({ list: 0, news: 0, asset: 0 }); // las fichas se abren siempre desde arriba
  const isGoingBack = useRef(false);

  const show = useCallback((next: Route) => {
    const current = viewOf(shownRoute.current);
    if (current !== 'asset') scroll.current[current] = window.scrollY;
    setRoute(next);
  }, []);

  useEffect(() => {
    const sync = () => {
      isGoingBack.current = false;
      show(readRoute());
    };
    window.addEventListener('popstate', sync);
    return () => window.removeEventListener('popstate', sync);
  }, [show]);

  useLayoutEffect(() => {
    if (shownRoute.current === route) return;
    shownRoute.current = route;
    window.scrollTo(0, scroll.current[viewOf(route)]);
  }, [route]);

  const push = useCallback(
    (url: string, state: EntryState) => {
      window.history.scrollRestoration = 'manual'; // lo hace el efecto de arriba
      window.history.pushState(state, '', url);
      show(readRoute());
    },
    [show]
  );

  const replace = useCallback(
    (url: string, state: EntryState | null) => {
      window.history.replaceState(state, '', url);
      show(readRoute());
    },
    [show]
  );

  const back = useCallback(() => {
    if (isGoingBack.current) return; // una segunda pulsación saldría de la aplicación
    isGoingBack.current = true;
    window.history.back(); // avisa con popstate
  }, []);

  const openAsset = useCallback(
    (next: AssetRef) => {
      const url = `#/activo/${next.type}/${encodeURIComponent(next.key)}`;
      const { asset, isNews } = readRoute();
      // De una ficha a otra: Atrás sigue llevando a la lista
      if (asset) replace(url, window.history.state);
      else push(url, { fromList: true, fromNews: isNews });
    },
    [push, replace]
  );

  const closeAsset = useCallback(() => {
    if (window.history.state?.fromList) back();
    else replace(listUrl(), null);
  }, [back, replace]);

  const openNews = useCallback(() => {
    const { asset, isNews } = readRoute();
    if (isNews) {
      if (asset) back();
      return;
    }
    scroll.current.news = 0;
    if (asset && window.history.state?.fromList) {
      replace(NEWS_HASH, { fromList: true });
      return;
    }
    // Ficha abierta por su dirección: que Atrás lleve a la lista
    if (asset) window.history.replaceState(null, '', listUrl());
    push(NEWS_HASH, { fromList: true });
  }, [back, push, replace]);

  /** Vuelve a las pestañas de la cartera, que se ven desde arriba. */
  const showList = useCallback(() => {
    const { asset, isNews } = readRoute();
    if (!asset && !isNews) return;
    const state: EntryState | null = window.history.state;
    if (state?.fromList && !state.fromNews) back();
    else replace(listUrl(), null);
    scroll.current.list = 0;
  }, [back, replace]);

  return { ...route, openAsset, closeAsset, openNews, showList };
}
