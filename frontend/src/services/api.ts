import axios from 'axios';
import type {
  InversionesResponse,
  NuevaInversionPayload,
  NuevaInversionResponse,
  EditarInversionPayload,
  RegistrarVentaPayload,
  RegistrarVentaResponse,
  PortfolioSnapshot,
} from '../types/investments';

export const API_BASE_URL =
  import.meta.env.VITE_API_URL || `http://${window.location.hostname}:8000`;

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 15000,
  headers: {
    'Content-Type': 'application/json',
  },
});

/**
 * Consulta la lista completa de inversiones (cryptos y skins) calculadas con precios de mercado.
 * @param force Si es true, fuerza la actualización en las APIs ignorando la caché TTL de SQLite.
 *              Usa un timeout extendido de 60s para no cortar la conexión mientras se consultan APIs externas.
 */
export async function getInversiones(force: boolean = false): Promise<InversionesResponse> {
  const url = force ? '/api/inversiones?force=true' : '/api/inversiones';
  const timeout = force ? 60000 : 15000;
  const response = await apiClient.get<InversionesResponse>(url, { timeout });
  return response.data;
}

/**
 * Registra una nueva inversión en el backend FastAPI.
 */
export async function createInversion(
  payload: NuevaInversionPayload
): Promise<NuevaInversionResponse> {
  const response = await apiClient.post<NuevaInversionResponse>(
    '/api/inversiones',
    payload
  );
  return response.data;
}

/**
 * Actualiza una inversión existente (crypto o skin).
 */
export async function updateInversion(
  tipo: 'crypto' | 'skin',
  id: number,
  payload: EditarInversionPayload
): Promise<{ message: string; id: number; tipo: string }> {
  const response = await apiClient.put<{ message: string; id: number; tipo: string }>(
    `/api/inversiones/${tipo}/${id}`,
    payload
  );
  return response.data;
}

/**
 * Elimina una inversión existente (sin registrar venta en realized_trades).
 */
export async function deleteInversion(
  tipo: 'crypto' | 'skin',
  id: number
): Promise<{ message: string; id: number; tipo: string }> {
  const response = await apiClient.delete<{ message: string; id: number; tipo: string }>(
    `/api/inversiones/${tipo}/${id}`
  );
  return response.data;
}

/**
 * Registra una venta parcial o total de una inversión activa y genera un registro en realized_trades.
 */
export async function sellInversion(
  tipo: 'crypto' | 'skin',
  id: number,
  payload: RegistrarVentaPayload
): Promise<RegistrarVentaResponse> {
  const response = await apiClient.post<RegistrarVentaResponse>(
    `/api/inversiones/${tipo}/${id}/vender`,
    payload
  );
  return response.data;
}

/**
 * Elimina un registro individual del historial de operaciones cerradas (realized_trades).
 */
export async function deleteRealizedTrade(
  tradeId: number
): Promise<{ status: string; id: number }> {
  const response = await apiClient.delete<{ status: string; id: number }>(
    `/api/realized-trades/${tradeId}`
  );
  return response.data;
}

/**
 * Consulta la serie histórica de snapshots diarios del patrimonio.
 */
export async function getSnapshots(limit: number = 365): Promise<PortfolioSnapshot[]> {
  const response = await apiClient.get<PortfolioSnapshot[]>('/api/snapshots', {
    params: { limit },
  });
  return response.data;
}

/**
 * Descarga un archivo de exportación (JSON o CSV) desde el backend vía Axios y dispara la descarga en el navegador.
 */
export async function downloadExportFile(
  endpoint: string,
  fallbackFilename: string
): Promise<void> {
  const response = await apiClient.get<Blob>(endpoint, {
    responseType: 'blob',
    timeout: 30000,
  });

  let filename = fallbackFilename;
  const disposition = response.headers?.['content-disposition'] as string | undefined;
  if (disposition) {
    const match = disposition.match(/filename\*?=(?:UTF-8'')?["']?([^"';]+)["']?/i);
    if (match?.[1]) {
      filename = decodeURIComponent(match[1].trim());
    }
  }

  const rawContentType = response.headers?.['content-type'];
  const contentType =
    typeof rawContentType === 'string' ? rawContentType : 'application/octet-stream';

  const blob = new Blob([response.data], { type: contentType });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
}

/**
 * Comprueba si el servidor FastAPI se encuentra accesible.
 */
export async function checkServerHealth(): Promise<boolean> {
  try {
    // Si /api/inversiones responde, el backend y la base de datos están operativos
    await apiClient.get('/api/inversiones', { timeout: 3000 });
    return true;
  } catch {
    return false;
  }
}
