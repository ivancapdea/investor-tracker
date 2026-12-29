import React, { useRef, useState } from 'react';
import * as Popover from '@radix-ui/react-popover';
import {
  RefreshCw,
  TrendingUp,
  ShieldCheck,
  AlertCircle,
  Eye,
  EyeOff,
  Plus,
  Scale,
  Download,
  HardDriveUpload,
  FileJson,
  FileSpreadsheet,
  History,
  Upload,
  ChevronDown,
} from 'lucide-react';
import type { OutsideBackup } from '../types/api';
import type { ServerStatus, ValuationMode } from '../types/investments';
import { downloadExportFile, getErrorMessage, restoreBackup } from '../services/api';
import { describeBackup, describeOutsideBackup } from '../utils/backupStatus';

interface HeaderProps {
  serverStatus: ServerStatus;
  isLoading: boolean;
  onRefresh: () => void;
  onRestored: () => void;
  pricesAsOf: Date | null;
  /** Última copia diaria del servidor; undefined mientras no se conoce. */
  lastBackupAt: string | null | undefined;
  /** La misma copia, repetida en la carpeta de BACKUP_COPY_DIR. */
  outsideBackup: OutsideBackup | undefined;
  isAnonymized: boolean;
  onToggleAnonymized: () => void;
  onOpenAddModal: () => void;
  valuationMode: ValuationMode;
  onToggleValuationMode: (mode: ValuationMode) => void;
}

export const Header: React.FC<HeaderProps> = ({
  serverStatus,
  isLoading,
  onRefresh,
  onRestored,
  pricesAsOf,
  lastBackupAt,
  outsideBackup,
  isAnonymized,
  onToggleAnonymized,
  onOpenAddModal,
  valuationMode,
  onToggleValuationMode,
}) => {
  const [isExportOpen, setIsExportOpen] = useState(false);
  const [isExporting, setIsExporting] = useState(false);
  const backup = lastBackupAt === undefined ? null : describeBackup(lastBackupAt);
  const outside = outsideBackup && describeOutsideBackup(outsideBackup);

  const handleExport = async (endpoint: string, fallbackPrefix: string, ext: string) => {
    const today = new Date().toISOString().slice(0, 10);
    setIsExporting(true);
    try {
      await downloadExportFile(endpoint, `${fallbackPrefix}_${today}.${ext}`);
      setIsExportOpen(false);
    } catch (err) {
      console.error('Error al exportar datos:', err);
      alert('No se pudo descargar el archivo de exportación. Verifica que el backend esté activo.');
    } finally {
      setIsExporting(false);
    }
  };

  const fileInputRef = useRef<HTMLInputElement>(null);

  const handleRestoreFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = ''; // permite volver a elegir el mismo archivo
    if (!file) return;
    if (
      !window.confirm(
        `¿Restaurar "${file.name}"?\n\nSustituirá todas las posiciones, ventas e histórico actuales. Antes se guardará una copia de la base actual en la carpeta backups.`
      )
    ) {
      return;
    }
    setIsExporting(true);
    try {
      const res = await restoreBackup(file);
      setIsExportOpen(false);
      alert(
        `${res.message}${res.warning ? `\n${res.warning}` : ''}\n${res.cryptos} criptos, ${res.skins} skins, ${res.realized_trades} ventas y ${res.portfolio_snapshots} días de histórico.`
      );
      onRestored();
    } catch (err) {
      alert(`No se pudo restaurar la copia. ${getErrorMessage(err, 'copia no válida.')}`);
    } finally {
      setIsExporting(false);
    }
  };

  return (
    <header className="sticky top-0 z-30 border-b border-zinc-800 bg-zinc-900/90 backdrop-blur-md">
      <div className="max-w-page mx-auto px-4 sm:px-6 lg:px-8">
        <div className="flex items-center justify-between h-16 sm:h-20">
          
          {/* Marca / Título */}
          <div className="flex items-center gap-3">
            <div className="flex items-center justify-center w-10 h-10 sm:w-11 sm:h-11 rounded-xl bg-gradient-to-tr from-emerald-500/20 to-cyan-500/20 border border-emerald-500/30 text-emerald-400 shadow-inner">
              <TrendingUp className="w-5 h-5 sm:w-6 sm:h-6" />
            </div>
            <div className="hidden sm:block">
              <div className="flex items-center gap-2">
                <h1 className="text-lg sm:text-xl font-bold tracking-tight text-zinc-100 whitespace-nowrap">
                  Investment Tracker
                </h1>
                <span className="hidden xl:inline-flex items-center px-2 py-0.5 rounded text-2xs font-semibold bg-zinc-800 text-zinc-400 border border-zinc-700/60 uppercase tracking-wider">
                  v1.0
                </span>
              </div>
              <p className="hidden lg:block text-xs text-zinc-400 whitespace-nowrap">
                Cartera de criptomonedas y CS Skins
              </p>
            </div>
          </div>

          {/* Acciones del Header */}
          <div className="flex items-center gap-2 sm:gap-3">
            
            {/* Selector Segmentado Global: Bruto vs Neto */}
            <div
              className="inline-flex items-center p-0.5 rounded-lg bg-zinc-950/80 border border-zinc-800 text-xs font-medium"
              title="Neto descuenta la comisión de venta de cada mercado: CSFloat 2 %, Steam 13,04 %, otros mercados de skins 5 %, criptomonedas 0,2 %"
            >
              <button
                type="button"
                onClick={() => onToggleValuationMode('gross')}
                className={`inline-flex items-center gap-1 px-2 py-1 rounded-md transition-all cursor-pointer ${
                  valuationMode === 'gross'
                    ? 'bg-zinc-800 text-zinc-100 shadow-sm font-semibold'
                    : 'text-zinc-400 hover:text-zinc-200'
                }`}
              >
                <span>Bruto</span>
              </button>
              <button
                type="button"
                onClick={() => onToggleValuationMode('net')}
                className={`inline-flex items-center gap-1 px-2 py-1 rounded-md transition-all cursor-pointer ${
                  valuationMode === 'net'
                    ? 'bg-emerald-600 text-white shadow-sm font-semibold'
                    : 'text-zinc-400 hover:text-zinc-200'
                }`}
              >
                <Scale className="w-3 h-3" />
                <span>Neto</span>
              </button>
            </div>

            {/* Botón de Modo Privacidad (Anonimización de datos) */}
            <button
              onClick={onToggleAnonymized}
              aria-label={
                isAnonymized
                  ? 'Desactivar modo privacidad (mostrar cifras)'
                  : 'Activar modo privacidad (ocultar cifras)'
              }
              title={
                isAnonymized
                  ? 'Modo Privacidad ACTIVO: Haz clic para mostrar importes'
                  : 'Modo Privacidad INACTIVO: Haz clic para ocultar importes'
              }
              className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 sm:px-3 sm:py-2 rounded-lg text-xs sm:text-sm font-medium border transition-all cursor-pointer ${
                isAnonymized
                  ? 'bg-amber-950/50 border-amber-800/80 text-amber-300 shadow-sm shadow-amber-950/50'
                  : 'bg-zinc-800 hover:bg-zinc-700 text-zinc-300 border-zinc-700/80 hover:border-zinc-600'
              }`}
            >
              {isAnonymized ? (
                <>
                  <EyeOff className="w-3.5 h-3.5 sm:w-4 sm:h-4 text-amber-400" />
                  <span className="hidden xl:inline">Privacidad</span>
                </>
              ) : (
                <>
                  <Eye className="w-3.5 h-3.5 sm:w-4 sm:h-4 text-zinc-400" />
                  <span className="hidden xl:inline">Ocultar</span>
                </>
              )}
            </button>

            {/* Menú de exportación y copias de seguridad */}
            <Popover.Root open={isExportOpen} onOpenChange={setIsExportOpen}>
              <Popover.Trigger asChild>
                <button
                  type="button"
                  disabled={isExporting}
                  aria-label="Exportar datos y copias de seguridad"
                  title="Exportar a CSV, guardar una copia de seguridad o restaurarla"
                  className="inline-flex items-center gap-1.5 px-2.5 py-1.5 sm:px-3 sm:py-2 rounded-lg text-xs sm:text-sm font-medium bg-zinc-800 hover:bg-zinc-700 text-zinc-300 border border-zinc-700/80 hover:border-zinc-600 transition-all cursor-pointer disabled:opacity-50"
                >
                  <Download className="w-3.5 h-3.5 sm:w-4 sm:h-4 text-cyan-400" />
                  <span className="hidden xl:inline">Exportar</span>
                  <ChevronDown className="w-3 h-3 text-zinc-400 hidden sm:inline" />
                </button>
              </Popover.Trigger>

              <Popover.Portal>
                <Popover.Content
                  sideOffset={8}
                  align="end"
                  collisionPadding={12}
                  className="w-64 rounded-xl bg-zinc-900 border border-zinc-800 shadow-2xl p-1.5 z-50 text-xs text-zinc-200 animate-in fade-in-0 zoom-in-95"
                >
                  <div className="px-2.5 py-1.5 text-2xs font-semibold uppercase tracking-wider text-zinc-500 border-b border-zinc-800/80 mb-1">
                    Exportar y copias
                  </div>

                  <button
                    type="button"
                    disabled={isExporting}
                    onClick={() => handleExport('/api/export/json', 'investment_tracker_backup', 'json')}
                    className="w-full flex items-center gap-2.5 px-2.5 py-2 rounded-lg text-left hover:bg-zinc-800/80 text-zinc-200 transition-colors cursor-pointer disabled:opacity-50"
                  >
                    <FileJson className="w-4 h-4 text-amber-400 shrink-0" />
                    <div className="min-w-0">
                      <div className="font-medium text-zinc-100">Copia completa (.json)</div>
                      <div className="text-2xs text-zinc-500 truncate">
                        Posiciones, ventas e histórico
                      </div>
                    </div>
                  </button>

                  <button
                    type="button"
                    disabled={isExporting}
                    onClick={() => handleExport('/api/export/csv?scope=active', 'cartera_activa', 'csv')}
                    className="w-full flex items-center gap-2.5 px-2.5 py-2 rounded-lg text-left hover:bg-zinc-800/80 text-zinc-200 transition-colors cursor-pointer disabled:opacity-50"
                  >
                    <FileSpreadsheet className="w-4 h-4 text-emerald-400 shrink-0" />
                    <div className="min-w-0">
                      <div className="font-medium text-zinc-100">Cartera activa (.csv)</div>
                      <div className="text-2xs text-zinc-500 truncate">
                        Criptomonedas y CS Skins, para Excel
                      </div>
                    </div>
                  </button>

                  <button
                    type="button"
                    disabled={isExporting}
                    onClick={() => handleExport('/api/export/csv?scope=trades', 'operaciones_cerradas', 'csv')}
                    className="w-full flex items-center gap-2.5 px-2.5 py-2 rounded-lg text-left hover:bg-zinc-800/80 text-zinc-200 transition-colors cursor-pointer disabled:opacity-50"
                  >
                    <History className="w-4 h-4 text-purple-400 shrink-0" />
                    <div className="min-w-0">
                      <div className="font-medium text-zinc-100">Historial de ventas (.csv)</div>
                      <div className="text-2xs text-zinc-500 truncate">
                        Operaciones y PnL realizado
                      </div>
                    </div>
                  </button>

                  <div className="h-px bg-zinc-800 my-1" />

                  <button
                    type="button"
                    disabled={isExporting}
                    onClick={() => fileInputRef.current?.click()}
                    className="w-full flex items-center gap-2.5 px-2.5 py-2 rounded-lg text-left hover:bg-zinc-800/80 text-zinc-200 transition-colors cursor-pointer disabled:opacity-50"
                  >
                    <Upload className="w-4 h-4 text-rose-400 shrink-0" />
                    <div className="min-w-0">
                      <div className="font-medium text-zinc-100">Restaurar copia (.json)</div>
                      <div className="text-2xs text-zinc-500 truncate">
                        Sustituye la cartera actual
                      </div>
                    </div>
                  </button>
                  <input
                    ref={fileInputRef}
                    type="file"
                    accept=".json,application/json"
                    aria-label="Archivo de copia de seguridad"
                    onChange={handleRestoreFile}
                    className="hidden"
                  />

                  {backup && (
                    <div
                      title="Se guarda una al día en la carpeta backups y se conservan las 30 últimas"
                      className={`flex items-center gap-2.5 px-2.5 pt-2 pb-1 mt-1 border-t border-zinc-800/80 text-2xs ${
                        backup.isLate ? 'text-amber-300' : 'text-zinc-500'
                      }`}
                    >
                      <ShieldCheck className="w-4 h-4 shrink-0" />
                      {backup.text}
                    </div>
                  )}
                  {outside && (
                    <div
                      title={
                        outsideBackup?.enabled
                          ? 'La copia diaria se repite en la carpeta indicada en BACKUP_COPY_DIR'
                          : 'Para protegerte de una avería, indica en .env una carpeta de otro disco: BACKUP_COPY_DIR'
                      }
                      className={`flex items-center gap-2.5 px-2.5 py-1 text-2xs ${
                        outside.isLate ? 'text-amber-300' : 'text-zinc-500'
                      }`}
                    >
                      <HardDriveUpload className="w-4 h-4 shrink-0" />
                      {outside.text}
                    </div>
                  )}
                </Popover.Content>
              </Popover.Portal>
            </Popover.Root>

            <button
              onClick={onOpenAddModal}
              aria-label="Nueva inversión"
              className="inline-flex items-center gap-1.5 px-3 py-1.5 sm:px-3.5 sm:py-2 rounded-lg text-xs sm:text-sm font-semibold bg-emerald-600 hover:bg-emerald-500 active:bg-emerald-700 text-white border border-emerald-500/40 shadow-sm shadow-emerald-950/60 transition-all cursor-pointer"
            >
              <Plus className="w-3.5 h-3.5 sm:w-4 sm:h-4 stroke-[2.5]" />
              <span className="hidden lg:inline whitespace-nowrap">Nueva inversión</span>
            </button>

            {/* Estado de la conexión con el servidor */}
            <div
              className={`hidden md:flex items-center gap-2 px-3 py-1.5 rounded-full text-xs font-medium border transition-colors ${
                serverStatus === 'online'
                  ? 'bg-emerald-950/40 border-emerald-800/60 text-emerald-300'
                  : serverStatus === 'checking'
                  ? 'bg-amber-950/40 border-amber-800/60 text-amber-300'
                  : 'bg-rose-950/40 border-rose-800/60 text-rose-300'
              }`}
              title={
                serverStatus === 'online'
                  ? 'Conectado al servidor'
                  : serverStatus === 'checking'
                  ? 'Comprobando la conexión'
                  : 'No se puede contactar con el servidor'
              }
            >
              <span className="relative flex h-2 w-2">
                {serverStatus === 'online' && (
                  <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75" />
                )}
                {serverStatus === 'checking' && (
                  <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-amber-400 opacity-75" />
                )}
                <span
                  className={`relative inline-flex rounded-full h-2 w-2 ${
                    serverStatus === 'online'
                      ? 'bg-emerald-500'
                      : serverStatus === 'checking'
                      ? 'bg-amber-500'
                      : 'bg-rose-500'
                  }`}
                />
              </span>

              <span>
                {serverStatus === 'online' && 'Conectado'}
                {serverStatus === 'checking' && 'Conectando...'}
                {serverStatus === 'offline' && 'Sin conexión'}
              </span>

              {serverStatus === 'online' && <ShieldCheck className="w-3.5 h-3.5 text-emerald-400" />}
              {serverStatus === 'offline' && <AlertCircle className="w-3.5 h-3.5 text-rose-400" />}
            </div>

            {/* Antigüedad de los precios */}
            {pricesAsOf && (
              <span
                className="hidden xl:block text-xs text-zinc-500 whitespace-nowrap"
                title="Momento de la cotización menos reciente de la cartera"
              >
                {pricesAsOf.toLocaleString('es-ES', {
                  // La fecha solo se muestra si los precios no son de hoy
                  ...(pricesAsOf.toDateString() === new Date().toDateString()
                    ? {}
                    : { day: '2-digit', month: '2-digit' }),
                  hour: '2-digit',
                  minute: '2-digit',
                })}
              </span>
            )}

            {/* Botón de Refresco */}
            <button
              onClick={onRefresh}
              disabled={isLoading}
              aria-label="Actualizar cotizaciones"
              title="Actualizar cotizaciones"
              className="inline-flex items-center gap-2 px-2.5 py-1.5 sm:px-3 sm:py-2 rounded-lg text-xs sm:text-sm font-medium bg-zinc-800 hover:bg-zinc-700 active:bg-zinc-800/80 text-zinc-200 border border-zinc-700/80 hover:border-zinc-600 transition-all shadow-sm disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer"
            >
              <RefreshCw
                className={`w-3.5 h-3.5 sm:w-4 sm:h-4 text-zinc-300 ${isLoading ? 'animate-spin text-emerald-400' : ''}`}
              />
              <span className="hidden xl:inline">
                {isLoading ? 'Actualizando...' : 'Actualizar'}
              </span>
            </button>
          </div>

        </div>
      </div>
    </header>
  );
};
