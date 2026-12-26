import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';

/** Activo de la cartera, identificado como en el servidor. */
export interface AssetRef {
  type: 'crypto' | 'skin';
  key: string;
}

const ROUTE = /^#\/activo\/(crypto|skin)\/(.+)$/;

function readRoute(): AssetRef | null {
  const match = ROUTE.exec(window.location.hash);
  if (!match) return null;
  try {
    return { type: match[1] as AssetRef['type'], key: decodeURIComponent(match[2]) };
  } catch {
    return null; // dirección mal escrita
  }
}

/**
 * Ficha de activo abierta, guardada en la dirección: así funcionan el botón Atrás, también el del
 * móvil, y recargar la página. Al cerrarla se vuelve al mismo punto de la lista.
 */
export function useAssetRoute() {
  const [asset, setAsset] = useState(readRoute);
  const listScroll = useRef(0);
  const shownAsset = useRef(asset);
  const isGoingBack = useRef(false);

  useEffect(() => {
    const sync = () => {
      isGoingBack.current = false;
      const next = readRoute();
      if (next && !shownAsset.current) listScroll.current = window.scrollY;
      setAsset(next);
    };
    window.addEventListener('popstate', sync);
    return () => window.removeEventListener('popstate', sync);
  }, []);

  useLayoutEffect(() => {
    if (shownAsset.current === asset) return;
    shownAsset.current = asset;
    window.scrollTo(0, asset ? 0 : listScroll.current);
  }, [asset]);

  const openAsset = useCallback((next: AssetRef) => {
    const url = `#/activo/${next.type}/${encodeURIComponent(next.key)}`;
    if (readRoute()) {
      // De una ficha a otra: Atrás sigue llevando a la lista
      window.history.replaceState(window.history.state, '', url);
    } else {
      listScroll.current = window.scrollY;
      window.history.scrollRestoration = 'manual'; // lo hace el efecto de arriba
      window.history.pushState({ fromList: true }, '', url);
    }
    setAsset(next);
  }, []);

  const closeAsset = useCallback(() => {
    if (isGoingBack.current) return; // una segunda pulsación saldría de la aplicación
    if (window.history.state?.fromList) {
      isGoingBack.current = true;
      window.history.back(); // avisa con popstate
    } else {
      window.history.replaceState(null, '', window.location.pathname + window.location.search);
      setAsset(null);
    }
  }, []);

  /** Para cambiar de pestaña desde una ficha: la lista nueva se ve desde arriba. */
  const forgetScroll = useCallback(() => {
    listScroll.current = 0;
  }, []);

  return { asset, openAsset, closeAsset, forgetScroll };
}
