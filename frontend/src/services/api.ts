import axios from 'axios';
import type {
  AlertasResponse,
  AlertSettings,
  InversionesResponse,
  NuevaAlertaPayload,
  NuevaInversionPayload,
  NuevaInversionResponse,
  EditarInversionPayload,
  FechasCompraResponse,
  RegistrarVentaPayload,
  RegistrarVentaResponse,
  PortfolioSnapshot,
  PriceHistoryResponse,
  RealizedTrade,
  RestoreResponse,
  SaldoEstablePayload,
  StablecoinBalance,
} from '../types/investments';
import type { NoticiasResponse } from '../types/news';

// En producción FastAPI sirve el frontend, así que la API está en el mismo origen
export const API_BASE_URL =
  import.meta.env.VITE_API_URL ||
  (import.meta.env.PROD ? '' : `http://${window.location.hostname}:8000`);

const REQUIRED_API_VERSION = 15;
const RELOADED_FOR_KEY = 'investor_app_reloaded_for';
// Guardar puede esperar a la consulta del cambio USD/EUR. Un corte prematuro mostraría un error
// aunque la operación se haya registrado.
const WRITE_TIMEOUT_MS = 60000;
const TOKEN_STORAGE_KEY = 'investor_app_access_token';

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 15000,
  headers: {
    'Content-Type': 'application/json',
  },
});

// Clave de acceso para usar la app desde otro dispositivo (APP_ACCESS_TOKEN en el servidor)
apiClient.interceptors.request.use((config) => {
  const token = getAccessToken();
  if (token) config.headers.set('X-Access-Token', encodeURIComponent(token));
  return config;
});

export function getAccessToken(): string {
  try {
    return localStorage.getItem(TOKEN_STORAGE_KEY) || '';
  } catch {
    return '';
  }
}

export function saveAccessToken(token: string): void {
  try {
    localStorage.setItem(TOKEN_STORAGE_KEY, token.trim());
  } catch {
    // Almacenamiento bloqueado: habrá que introducirla de nuevo
  }
}

/** True si el servidor rechazó la petición por falta de clave o clave incorrecta. */
export function isTokenRequired(err: unknown): boolean {
  return axios.isAxiosError(err) && err.response?.data?.code === 'token_required';
}

/** Convierte cualquier error de la API en un mensaje legible. */
export function getErrorMessage(err: unknown, fallback: string): string {
  if (axios.isAxiosError(err)) {
    if (!err.response) {
      return 'No se pudo conectar con el servidor. Comprueba que la aplicación esté iniciada.';
    }
    const detail: unknown = err.response.data?.detail;
    if (typeof detail === 'string') return detail;
    // Los errores de validación de FastAPI llegan como lista de objetos
    if (Array.isArray(detail) && typeof detail[0]?.msg === 'string') {
      return detail[0].msg.replace(/^Value error, /, '');
    }
    return `Error ${err.response.status}: ${fallback}`;
  }
  return err instanceof Error ? err.message : fallback;
}

/**
 * Consulta la lista completa de inversiones con los últimos precios guardados.
 * @param mode Con 'force' el servidor inicia además un refresco de cotizaciones en segundo plano
 *             (la respuesta llega con refreshing=true); con 'passive', solo lee lo guardado.
 */
export type LoadMode = 'normal' | 'force' | 'passive';

export async function getInversiones(mode: LoadMode = 'normal'): Promise<InversionesResponse> {
  const url = mode === 'normal' ? '/api/inversiones' : `/api/inversiones?${mode}=true`;
  const response = await apiClient.get<InversionesResponse>(url);
  checkApiVersion(response.data.api_version);
  return response.data;
}

/** La página y el servidor se actualizan por separado: comprueba que sean compatibles. */
function checkApiVersion(serverVersion: number | undefined): void {
  if (serverVersion === REQUIRED_API_VERSION) return;

  if (serverVersion !== undefined && serverVersion > REQUIRED_API_VERSION) {
    // La antigua es esta página: se recarga sola, una vez por versión para no entrar en bucle
    if (sessionStorage.getItem(RELOADED_FOR_KEY) !== String(serverVersion)) {
      sessionStorage.setItem(RELOADED_FOR_KEY, String(serverVersion));
      window.location.reload();
    }
    throw new Error('Esta página es de una versión anterior. Recárgala con Ctrl+F5.');
  }

  throw new Error(
    'El servidor en marcha es de una versión anterior. Ejecuta detener_app.bat y vuelve a iniciar la aplicación.'
  );
}

/**
 * Registra una nueva inversión en el backend FastAPI.
 */
export async function createInversion(
  payload: NuevaInversionPayload
): Promise<NuevaInversionResponse> {
  const response = await apiClient.post<NuevaInversionResponse>(
    '/api/inversiones',
    payload,
    { timeout: WRITE_TIMEOUT_MS }
  );
  return response.data;
}

/**
 * Actualiza una inversión existente (crypto o skin).
 */
export async function updateInversion(
  tipo: 'crypto' | 'skin',
  id: string,
  payload: EditarInversionPayload
): Promise<NuevaInversionResponse> {
  const response = await apiClient.put<NuevaInversionResponse>(
    `/api/inversiones/${tipo}/${id}`,
    payload,
    { timeout: WRITE_TIMEOUT_MS }
  );
  return response.data;
}

/**
 * Pone fecha a varias compras de cripto; el servidor recalcula su coste en euros.
 */
export async function saveBuyDates(
  fechas: { id: string; version: string; buy_date: string }[],
  confirmSalesChange: boolean
): Promise<FechasCompraResponse> {
  const response = await apiClient.put<FechasCompraResponse>(
    '/api/inversiones/fechas-compra',
    { fechas, confirm_sales_change: confirmSalesChange },
    { timeout: WRITE_TIMEOUT_MS }
  );
  return response.data;
}

/** Guarda el saldo de una moneda estable: nuevo o, si se indica cuál, el existente. */
export async function saveStablecoin(
  payload: SaldoEstablePayload,
  existing: StablecoinBalance | null
): Promise<void> {
  if (!existing) await apiClient.post('/api/estables', payload);
  else await apiClient.put(`/api/estables/${existing.id}`, { ...payload, version: existing.version });
}

export async function deleteStablecoin({ id, version }: StablecoinBalance): Promise<void> {
  await apiClient.delete(`/api/estables/${id}`, { params: { version } });
}

/** Alertas activas, avisos recibidos, ajustes y activos disponibles. */
export async function getAlerts(): Promise<AlertasResponse> {
  const response = await apiClient.get<AlertasResponse>('/api/alertas');
  return response.data;
}

export async function createAlert(payload: NuevaAlertaPayload): Promise<void> {
  await apiClient.post('/api/alertas', payload);
}

export async function deleteAlert(id: number): Promise<void> {
  await apiClient.delete(`/api/alertas/${id}`);
}

export async function markAlertEventsRead(): Promise<void> {
  await apiClient.post('/api/alertas/leidos');
}

export async function saveAlertSettings(settings: AlertSettings): Promise<void> {
  await apiClient.put('/api/alertas/ajustes', settings);
}

/** Muestra una notificación de Windows en el ordenador del servidor. */
export async function sendTestNotification(): Promise<void> {
  await apiClient.post('/api/alertas/prueba', null, { timeout: WRITE_TIMEOUT_MS });
}

/** Noticias guardadas en el servidor; con force, vuelve a consultar los medios que lo admitan. */
export async function getNews(force = false): Promise<NoticiasResponse> {
  const response = await apiClient.get<NoticiasResponse>('/api/noticias', { params: { force } });
  return response.data;
}

/**
 * Manda una compra a la papelera (sin registrar venta).
 */
export async function deleteInversion(
  tipo: 'crypto' | 'skin',
  { id, version }: { id: string; version: string }
): Promise<void> {
  await apiClient.delete(`/api/inversiones/${tipo}/${id}`, { params: { version } });
}

/** Devuelve a la cartera una compra de la papelera. */
export async function restorePurchase(id: string): Promise<void> {
  await apiClient.post(`/api/papelera/${id}/restaurar`, null, { timeout: WRITE_TIMEOUT_MS });
}

/** Elimina definitivamente una compra de la papelera. */
export async function purgePurchase(id: string): Promise<void> {
  await apiClient.delete(`/api/papelera/${id}`);
}

/**
 * Registra una venta parcial o total de una inversión activa y la añade a las operaciones cerradas.
 */
export async function sellInversion(
  tipo: 'crypto' | 'skin',
  id: string,
  payload: RegistrarVentaPayload
): Promise<RegistrarVentaResponse> {
  const response = await apiClient.post<RegistrarVentaResponse>(
    `/api/inversiones/${tipo}/${id}/vender`,
    payload,
    { timeout: WRITE_TIMEOUT_MS }
  );
  return response.data;
}

/**
 * Deshace una venta: la quita del historial y devuelve sus unidades a su compra.
 */
export async function undoRealizedTrade(trade: RealizedTrade): Promise<{ message: string }> {
  const response = await apiClient.post<{ message: string }>(
    `/api/realized-trades/${trade.id}/deshacer`,
    null,
    { timeout: WRITE_TIMEOUT_MS }
  );
  return response.data;
}

/**
 * Borra una venta del historial sin devolver sus unidades a la cartera.
 */
export async function deleteRealizedTrade(trade: RealizedTrade): Promise<void> {
  await apiClient.delete(`/api/realized-trades/${trade.id}`);
}

/**
 * Consulta el precio diario de un activo. La primera vez el servidor tiene que descargarlo.
 */
export async function getPriceHistory(
  assetType: 'crypto' | 'skin',
  assetKey: string,
  signal: AbortSignal
): Promise<PriceHistoryResponse> {
  const response = await apiClient.get<PriceHistoryResponse>('/api/historico', {
    params: { asset_type: assetType, asset_key: assetKey },
    timeout: 60000,
    signal,
  });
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
 * Sustituye toda la cartera por el contenido de una copia JSON exportada desde la aplicación.
 */
export async function restoreBackup(file: File): Promise<RestoreResponse> {
  let backup: unknown;
  try {
    backup = JSON.parse(await file.text());
  } catch {
    throw new Error('El archivo no es un JSON válido.');
  }
  const response = await apiClient.post<RestoreResponse>('/api/import/json', backup, {
    timeout: 30000,
  });
  return response.data;
}
