import { useLayoutEffect, useRef, useState, useSyncExternalStore } from 'react';
import { createNavigation } from './navigation';

/** Qué se ve según la dirección, y cómo ir a otra vista. */
export function useRoute() {
  const [{ getRoute, subscribe, restoreScroll, ...actions }] = useState(() => createNavigation(window));
  const route = useSyncExternalStore(subscribe, getRoute);

  const shownRoute = useRef(route);
  useLayoutEffect(() => {
    if (shownRoute.current === route) return; // al cargar, la posición es cosa del navegador
    shownRoute.current = route;
    restoreScroll();
  }, [route, restoreScroll]);

  return { ...route, ...actions };
}
