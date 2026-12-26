import React from 'react';

interface NewsLinkProps {
  href: string;
  /** Idioma del texto, si no es el de la página. */
  lang?: string;
  className?: string;
  children: string;
}

/** Enlace a otra web, en una pestaña nueva. */
export const NewsLink: React.FC<NewsLinkProps> = ({ href, lang, className = '', children }) => (
  // relative: el texto oculto se coloca respecto al enlace y no ensancha la página
  <a
    href={href}
    target="_blank"
    rel="noopener noreferrer"
    className={`relative rounded-sm wrap-anywhere transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-emerald-400 ${className}`}
  >
    <span lang={lang}>{children}</span>
    <span className="sr-only"> (se abre en otra pestaña)</span>
  </a>
);
