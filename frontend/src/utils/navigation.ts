/** Activo de la cartera, identificado como en el servidor. */
export interface AssetRef {
  type: 'crypto' | 'skin';
  key: string;
}

export interface Route {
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

const viewOf = ({ asset, isNews }: Route) => (asset ? 'asset' : isNews ? 'news' : 'list');

/**
 * Ficha de activo o Noticias, guardadas en la dirección: así funcionan el botón Atrás, también el
 * del móvil, y recargar la página. Al volver se recupera el mismo punto de la lista.
 */
export function createNavigation(tab: Window) {
  const readAsset = (): AssetRef | null => {
    const match = ASSET_HASH.exec(tab.location.hash);
    if (!match) return null;
    try {
      return { type: match[1] as AssetRef['type'], key: decodeURIComponent(match[2]) };
    } catch {
      return null; // dirección mal escrita
    }
  };
  const readRoute = (): Route => {
    const asset = readAsset();
    return {
      asset,
      isNews: asset ? !!tab.history.state?.fromNews : tab.location.hash === NEWS_HASH,
    };
  };
  const listUrl = () => tab.location.pathname + tab.location.search;

  let route = readRoute();
  let isGoingBack = false;
  const scroll = { list: 0, news: 0, asset: 0 }; // las fichas se abren siempre desde arriba
  const listeners = new Set<() => void>();

  const show = () => {
    const current = viewOf(route);
    if (current !== 'asset') scroll[current] = tab.scrollY;
    route = readRoute();
    listeners.forEach((notify) => notify());
  };
  const onPopState = () => {
    isGoingBack = false;
    show();
  };
  const push = (url: string, state: EntryState) => {
    tab.history.scrollRestoration = 'manual'; // lo hace restoreScroll
    tab.history.pushState(state, '', url);
    show();
  };
  const replace = (url: string, state: EntryState | null) => {
    tab.history.replaceState(state, '', url);
    show();
  };
  const back = () => {
    if (isGoingBack) return; // una segunda pulsación saldría de la aplicación
    isGoingBack = true;
    tab.history.back(); // avisa con popstate
  };

  return {
    getRoute: () => route,

    subscribe(listener: () => void) {
      if (listeners.size === 0) tab.addEventListener('popstate', onPopState);
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
        if (listeners.size === 0) tab.removeEventListener('popstate', onPopState);
      };
    },

    /** Se llama con la vista nueva ya en pantalla. */
    restoreScroll: () => tab.scrollTo(0, scroll[viewOf(route)]),

    openAsset(next: AssetRef) {
      const url = `#/activo/${next.type}/${encodeURIComponent(next.key)}`;
      const { asset, isNews } = readRoute();
      // De una ficha a otra: Atrás sigue llevando a la lista
      if (asset) replace(url, tab.history.state);
      else push(url, { fromList: true, fromNews: isNews });
    },

    closeAsset() {
      if (tab.history.state?.fromList) back();
      else replace(listUrl(), null);
    },

    openNews() {
      const { asset, isNews } = readRoute();
      if (isNews) {
        if (asset) back();
        return;
      }
      scroll.news = 0;
      if (asset && tab.history.state?.fromList) {
        replace(NEWS_HASH, { fromList: true });
        return;
      }
      // Ficha abierta por su dirección: que Atrás lleve a la lista
      if (asset) tab.history.replaceState(null, '', listUrl());
      push(NEWS_HASH, { fromList: true });
    },

    /** Vuelve a las pestañas de la cartera, que se ven desde arriba. */
    showList() {
      const { asset, isNews } = readRoute();
      if (!asset && !isNews) return;
      scroll.list = 0;
      const state: EntryState | null = tab.history.state;
      if (state?.fromList && !state.fromNews) back();
      else replace(listUrl(), null);
    },
  };
}
