import { Component, Suspense, type ReactNode } from 'react';

interface ChartSlotProps {
  /** Tamaño del hueco mientras no está el gráfico. */
  className?: string;
  children: ReactNode;
}

/**
 * Hueco de un gráfico, que se descarga aparte del resto de la página. Si no llega, por ejemplo
 * porque la aplicación se ha actualizado con la página abierta, el resto sigue funcionando.
 */
export class ChartSlot extends Component<ChartSlotProps, { hasFailed: boolean }> {
  state = { hasFailed: false };

  static getDerivedStateFromError() {
    return { hasFailed: true };
  }

  render() {
    const { className = 'h-full', children } = this.props;
    if (!this.state.hasFailed) {
      return <Suspense fallback={<div className={className} />}>{children}</Suspense>;
    }
    return (
      <div
        role="alert"
        className={`${className} flex flex-col items-center justify-center gap-2 text-center text-xs text-zinc-400`}
      >
        No se ha podido mostrar el gráfico.
        <button type="button" onClick={() => window.location.reload()} className="btn-secondary">
          Recargar la página
        </button>
      </div>
    );
  }
}
