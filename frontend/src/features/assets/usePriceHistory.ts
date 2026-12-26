import { useCallback, useEffect, useState } from 'react';
import { getErrorMessage, getPriceHistory } from '../../services/api';
import type { PriceHistoryResponse } from '../../types/investments';
import type { AssetRef } from '../../utils/useAssetRoute';

/** Histórico de precios de un activo; se vuelve a pedir si cambia la fecha de su primera compra. */
export function usePriceHistory({ type, key }: AssetRef, firstBuyDate: string | null) {
  const [history, setHistory] = useState<PriceHistoryResponse | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    getPriceHistory(type, key, controller.signal)
      .then(setHistory)
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        setErrorMessage(getErrorMessage(err, 'no se pudo consultar el histórico de precios.'));
      });
    return () => controller.abort();
  }, [type, key, firstBuyDate, attempt]);

  const retry = useCallback(() => {
    setErrorMessage(null);
    setAttempt((prev) => prev + 1);
  }, []);

  return { history, errorMessage, retry };
}
