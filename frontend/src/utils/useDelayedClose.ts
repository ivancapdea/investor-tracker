import { useCallback, useEffect, useRef } from 'react';

/**
 * Cierra un formulario poco después de guardar; si el servidor devolvió un aviso, deja tiempo
 * para leerlo. cancel() anula el cierre pendiente cuando el usuario cierra antes.
 */
export function useDelayedClose() {
  const timer = useRef<number | undefined>(undefined);
  const cancel = useCallback(() => window.clearTimeout(timer.current), []);
  useEffect(() => cancel, [cancel]);

  const schedule = useCallback(
    (close: () => void, warning?: string | null) => {
      cancel();
      timer.current = window.setTimeout(close, warning ? 8000 : 700);
    },
    [cancel]
  );
  return { schedule, cancel };
}
