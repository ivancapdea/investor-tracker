import type { OutsideBackup } from '../types/api';
import { formatMoment } from './formatters';

// La copia es diaria y se comprueba cada 15 minutos: pasado este tiempo es que está fallando
const BACKUP_LATE_MS = 25 * 60 * 60 * 1000;

interface BackupStatus {
  text: string;
  isLate: boolean;
}

const isLate = (at: string, now: Date) => now.getTime() - new Date(at).getTime() > BACKUP_LATE_MS;

export function describeBackup(lastAt: string | null, now = new Date()): BackupStatus {
  if (!lastAt) return { text: 'Todavía no hay ninguna copia automática', isLate: true };
  return { text: `Última copia automática: ${formatMoment(new Date(lastAt))}`, isLate: isLate(lastAt, now) };
}

export function describeOutsideBackup(outside: OutsideBackup, now = new Date()): BackupStatus {
  if (!outside.enabled) return { text: 'Sin copia fuera de este disco', isLate: false };
  if (outside.failed) {
    return {
      text: 'No se ha podido copiar fuera del disco: comprueba que la carpeta está disponible',
      isLate: true,
    };
  }
  if (!outside.last_at) return { text: 'Copia fuera del disco: pendiente', isLate: false };
  return { text: `Fuera del disco: ${formatMoment(new Date(outside.last_at))}`, isLate: isLate(outside.last_at, now) };
}
