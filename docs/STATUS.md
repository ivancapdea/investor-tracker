# Estado — 2026-12-24

**Rama:** `correcciones-auditoria`, base `70cf139`. Todo lo posterior está sin commit (lo hará Iván al dar el visto bueno).

**Hecho antes:** auditoría corregida, copias JSON, scripts de arranque/parada y acceso remoto con Tailscale (en uso).

**Hecho hoy (coherencia visual):**
- `AssetTable.tsx`: tabla única para criptos y skins; `CryptoList`/`SkinsList` solo definen sus columnas de precio.
- `utils/formatters.ts`: todos los números en formato español; los formularios aceptan `1.234,56` y `1234.56`.
- `index.css`: colores de superficie, tamaño mínimo de texto, ancho de página y estilos de formulario comunes.
- El navegador ya no reutiliza una página antigua tras actualizar (`FrontendFiles` en `main.py`, recarga automática en `api.ts`).
- Tarjeta «Variación de hoy» y tabla `price_history` (un precio por activo y día, incluida en la copia JSON). `API_VERSION` 3.

**Verificación:** 53 tests, `tsc -b` y ESLint sin errores; navegador con copia de la base a 1440, 1280, 1024 y 375 px
(alta, edición, venta, DCA, neto y privado). Primer arranque simulado: 40 precios iniciales, base real intacta.
**Sin verificar:** `iniciar_app.bat`; la variación con datos reales de dos días.

**Pendiente:** fechas de compra de las criptos (coste en EUR estimado); `npm audit fix`; después alertas, ficha de activo
con gráfico, pestaña de noticias y, cuando Iván avise, Android.
**Próximo paso:** `detener_app.bat`, `iniciar_app.vbs`, revisar la app y hacer el commit.
