import { useCallback, useEffect, useState } from 'react';
import { getAlerts } from '../../services/api';
import type { AlertsResponse, PortfolioResponse } from '../../types/api';

const POLL_MS = 60000;

/** Alertas y avisos de precio. Se consultan con cada carga de la cartera y, después, cada minuto. */
export function useAlerts(portfolio: PortfolioResponse | null) {
  const [alerts, setAlerts] = useState<AlertsResponse | null>(null);

  const reloadAlerts = useCallback(async () => {
    setAlerts(await getAlerts());
  }, []);

  useEffect(() => {
    if (!portfolio) return;
    // Si no hay conexión, ya lo avisa la carga de la cartera
    const load = () => reloadAlerts().catch(() => undefined);
    load();
    const timer = setInterval(load, POLL_MS);
    return () => clearInterval(timer);
  }, [portfolio, reloadAlerts]);

  return { alerts, reloadAlerts };
}
