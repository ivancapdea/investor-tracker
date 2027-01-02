# Investment Tracker

[![Tests](https://github.com/ivancapdea/investor-tracker/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/ivancapdea/investor-tracker/actions/workflows/tests.yml?query=branch%3Amain)

Aplicación local para seguir una cartera de criptomonedas y skins de CS2: valor en euros, ganancias y
pérdidas, resultado del dinero que has puesto, evolución diaria, movimientos de precio, alertas, una ficha por activo con su precio
histórico y tus compras, y noticias que pueden afectar a tu cartera. Los datos se guardan en tu
ordenador, en una base SQLite que no se sube al repositorio.

Backend en FastAPI y SQLAlchemy; interfaz en React, Vite y Tailwind.

![Resumen de la cartera: valor total, variación de hoy, gráfico de evolución, distribución por activo, noticias destacadas y resultado del dinero puesto](capturas/resumen.png)

<p align="center">
  <img src="capturas/ficha.png" width="42%" alt="Ficha de Solana: gráfico del precio histórico con las compras marcadas">
  <img src="capturas/noticias.png" width="42%" alt="Página de noticias: destacadas con el motivo por el que importan y principio de la lista completa">
  <img src="capturas/movil.png" width="12%" alt="Resumen de la cartera en la pantalla de un móvil">
</p>

Las capturas son de la demo: la cartera, los precios y las noticias son inventados.

## Probar la demo

**[Abrir la demo en el navegador](https://ivancapdea.github.io/investor-tracker/)**, también desde el móvil. Es la misma página con datos inventados y un servidor simulado dentro del navegador: no exporta ni restaura copias, y lo que se cambia se pierde al recargar. `.github/workflows/demo.yml` la publica con cada cambio en `main`.

Este comando la deja en un solo archivo, `frontend\dist-demo\demo-investment-tracker.html`, que se abre en un ordenador con doble clic y funciona sin internet:

```
npm --prefix frontend run build:demo
```

Para probarla con el servidor de verdad, con Python y Node.js instalados y el repositorio clonado (pasos 1 y 2 de la instalación), desde PowerShell y en su carpeta:

```
.\instalar.bat
venv\Scripts\python demo.py
```

Ábrela en `http://localhost:8010` y ciérrala con Ctrl+C. Usa datos inventados y una carpeta temporal: no toca tu cartera ni sale a la red.

## Instalación (Windows)

1. Instala [Python 3.14](https://www.python.org/downloads/) (marca «Add python.exe to PATH») y [Node.js 24](https://nodejs.org/).
2. Clona el repositorio:

   ```
   git clone https://github.com/ivancapdea/investor-tracker.git
   ```

3. Ejecuta `instalar.bat`. Instala las dependencias, compila la interfaz y crea `.env`.
4. Abre la aplicación con `iniciar_app.vbs`. Se inicia en segundo plano en `http://localhost:8000`, con la cartera vacía.

Para cerrarla usa `detener_app.bat`. Tras descargar una versión nueva: `detener_app.bat`, `instalar.bat` e `iniciar_app.vbs`.

## Configuración (opcional)

Se escriben en `.env` y se leen al arrancar:

| Variable | Para qué sirve |
|---|---|
| `CSFLOAT_API_KEY` | Precios de CSFloat. Sin ella, las skins usan Steam y otros mercados. |
| `STEAMWEBAPI_KEY` | Precios de más mercados de skins. |
| `APP_ACCESS_TOKEN` | Clave para entrar desde otros dispositivos. Vacía, la app solo responde en este equipo. |
| `BACKUP_COPY_DIR` | Carpeta de otro disco donde se repite la copia diaria. Vacía = solo en `backups/`. |
| `DISABLED_SOURCES` | Fuentes que no se consultan, separadas por comas: `waxpeer,bit2me`. La lista completa está en `configuracion.py`. |

Si un valor está mal escrito, la app no arranca y el motivo queda en `arranque.log`.

## De dónde salen los precios

| | Precio actual | Histórico de la ficha |
|---|---|---|
| Criptomonedas | CoinGecko | Binance y KuCoin; si no cotizan ahí, CoinGecko (solo el último año) |
| Skins | CSFloat, Steam y otros mercados | Ventas en CSFloat, sin las de precio atípico |

El histórico se descarga al abrir cada ficha y se guarda en `cache/`, que se puede borrar: se vuelve a descargar. La dirección de CSFloat para el histórico no está documentada, así que podría dejar de funcionar.

## De dónde salen las noticias

| | Fuentes |
|---|---|
| Criptomonedas | CriptoNoticias, Bit2Me News e Investing |
| Economía y política | Europa Press, DW, Investing, Banco Central Europeo y Reserva Federal |
| Bolsa | Cinco Días |
| CS2 | Notas oficiales de Counter-Strike 2 en Steam y cambios en los archivos del juego, de [GameTracking-CS2](https://github.com/SteamTracking/GameTracking-CS2) |

Se consultan cada 15 minutos con la página abierta y cada hora si solo está en marcha la aplicación. Siempre se piden las mismas fuentes y no se les envía nada de tu cartera: las noticias destacadas se eligen en tu ordenador, con reglas fijas. De X solo hay enlaces a cuentas de la comunidad; la aplicación no lee nada de allí.

GameTracking-CS2 compara los archivos de cada versión del juego, y a veces muestra algo antes de que Valve lo anuncie. Solo aparece lo que puede afectar a los precios de las skins, y se destaca si la nota oficial no lo menciona. Son resúmenes en inglés hechos por una IA: pueden tener errores, y lo que recogen puede no llegar a publicarse.

También se guardan en `cache/`. Si borras esa carpeta, se pierden las noticias que las fuentes ya no listan.

## Llevar la cartera a otro ordenador

1. En el equipo actual: «Exportar» → «Copia completa (.json)».
2. Pasa el archivo por un medio privado (USB, nube personal). Contiene toda la cartera: no lo subas al repositorio.
3. En el equipo nuevo: «Exportar» → «Restaurar copia (.json)».

La copia no incluye `.env` ni los porcentajes de los avisos automáticos. Cada equipo tiene su propia base: los cambios no se sincronizan entre ellos.

## Saber si ganas o pierdes de verdad

El PnL compara cada compra con su precio de hoy. El «resultado real» del resumen compara todo el dinero que has puesto con lo que has sacado y lo que vale hoy, así que también incluye comisiones, ventas antiguas y pérdidas que no estén registradas.

Para calcularlo hay que apuntar en «Aportaciones» lo que has ingresado en tus cuentas de criptomonedas y lo que has retirado. Mover dinero entre tus cuentas no cuenta. Las skins se suman solas, porque se pagan siempre desde fuera.

- Al registrar una compra o una venta de criptomonedas, la aplicación pregunta de dónde sale el dinero o adónde va. Si usas un saldo de moneda estable, lo ajusta a la vez. Deshacer la venta o eliminar la compra no devuelve ese saldo: hay que corregirlo a mano.
- Lo que salió sin que sepas adónde cuenta como retirado, y el resumen avisa de cuánto cambiaría el resultado si se hubiera perdido.
- La rentabilidad anual tiene en cuenta cuándo entró y salió cada cantidad (XIRR). Solo aparece si todas tienen fecha y ha pasado un año desde la primera.

Si tienes muchos movimientos, `importar_aportaciones.py` los lee de un CSV. Sin `--guardar` solo enseña lo que haría; al principio del archivo se explican las columnas.

## Saber dónde está cada moneda

En la pestaña de criptomonedas, la vista «Por lugar» agrupa lo que tienes en cada exchange o monedero, y «DCA» enseña cómo está repartida cada moneda.

- Al empezar todo aparece en «Sin ubicar». Con «Indicar dónde está» se ubica de una vez o moneda a moneda, sin que cambie ninguna cifra.
- «Mover» apunta un traspaso entre tus cuentas con lo que ha salido y lo que ha llegado. La diferencia es la comisión: esas unidades se restan, pero lo que costaron se conserva, así que baja el PnL. No cuenta como venta ni como retirada.
- El botón del reloj abre la lista de traspasos, donde se puede deshacer cualquiera si lo que llegó no se ha vendido ni movido después.

La aplicación no se conecta a tus cuentas: solo sabe lo que apuntas.

## Eliminar una compra

«Eliminar» la manda a la papelera y deja de contar en la cartera. El botón «Papelera», encima de la tabla, permite restaurarla o eliminarla definitivamente; a los 30 días se elimina sola. Las copias de seguridad ya hechas la conservan.

Una compra con ventas no se puede eliminar: antes hay que deshacerlas. Si solo tiene un dato mal, se corrige con «Editar posición», que recalcula el beneficio de sus ventas y avisa antes de guardarlo.

## Copias de seguridad

Con la app abierta se guarda una copia al día en `backups/` y se conservan las 30 últimas. El menú «Exportar» indica cuándo se hizo la más reciente. También se guarda una antes de restaurar, de importar o de actualizar la base; de esas se conservan siempre las 20 últimas y todas las de los últimos 30 días.

Para volver a una de ellas: `detener_app.bat`, sustituye `inversiones.db` por el archivo elegido (con ese mismo nombre) e `iniciar_app.vbs`.

Están en el mismo disco que la base. Para protegerte de una avería, indica en `.env` una carpeta de otro disco, de un USB o de una nube, y la copia diaria se repetirá allí:

```
BACKUP_COPY_DIR=E:/Copias
```

- Reinicia la app después de cambiarlo. El menú «Exportar» dice cuándo llegó la última y avisa si falla.
- La carpeta tiene que existir. Si el USB no está conectado, la app funciona igual y lo reintenta cada 15 minutos.
- La copia **no va cifrada**: quien abra esa carpeta puede ver tu cartera.
- Usa una carpeta distinta para cada equipo: la app borra las copias diarias que pasen de 30.

## Acceso desde el móvil

Con [Tailscale](https://tailscale.com/) en ambos dispositivos y `APP_ACCESS_TOKEN` definida:

```
tailscale serve --bg 8000
```

## Arquitectura

| Módulo o carpeta | Para qué sirve |
|---|---|
| `main.py` | Arranca el servidor, sirve la página compilada y actualiza precios y noticias cada cierto tiempo. |
| `configuracion.py` | Lee y comprueba `.env`. Es el único archivo que lo hace. |
| `database.py` | Define las tablas, las pone al día al arrancar y hace las copias de seguridad. |
| `migraciones/` | Cambios de la base de datos, uno por archivo y en orden (Alembic). |
| `schemas.py` | Valida los datos que recibe la API. |
| `respuestas.py` | Define lo que responde cada ruta. |
| `generar_tipos.py` | Escribe con los dos anteriores los tipos de TypeScript de la página. |
| `security.py` | Decide qué peticiones se admiten. |
| `registro.py` | Escribe los avisos y errores en `servidor.log`, sin importes, cantidades ni claves. |
| `importar_datos.py` | Importa la cartera desde un CSV de Google Sheets. |
| `importar_aportaciones.py` | Importa aportaciones y retiradas desde un CSV. |
| `demo.py` | Arranca la aplicación con una cartera inventada. |
| `frontend/demo/` | La misma cartera en un solo archivo, sin servidor. |
| `routers/` | Rutas de la API, un archivo por área: validan, llaman a un caso de uso o a un servicio y responden. |
| `casos_de_uso/` | Operaciones que cambian la cartera: registrar, editar, vender, deshacer, mover entre cuentas, apuntar dinero que entra o sale, eliminar y restaurar. |
| `dominio/` | Reglas de cálculo sin base de datos, red ni reloj: libro de movimientos, dónde está cada moneda, coste, venta, valoración, precio de las skins, comisiones y resultado del dinero puesto. |
| `proveedores/` | Consulta los precios y el cambio USD/EUR en los servicios externos, un archivo por fuente. |
| `services/exchange.py` | Guarda el cambio USD/EUR y lo renueva cada 12 horas. |
| `services/skin_prices.py` | Contrasta lo que dice cada mercado y elige el precio de cada skin. |
| `services/ledger.py` | Lee y escribe el libro de movimientos. |
| `services/portfolio_service.py` | Actualiza los precios en segundo plano, valora las posiciones y guarda la evolución diaria. |
| `services/portfolio_view.py` | Prepara lo que enseña la página: cada activo con sus compras, los totales, el reparto y los mayores movimientos, en bruto y en neto. |
| `services/places.py` | Prepara lo que hay en cada lugar y la lista de traspasos. |
| `services/contributions.py` | Prepara el resultado real y la lista de aportaciones y retiradas. |
| `services/price_series.py` | Descarga el histórico de precios de cada ficha y lo guarda en `cache/`. |
| `services/alerts.py` | Comprueba los precios objetivo y los movimientos bruscos tras cada actualización. |
| `services/notifications.py` | Muestra las notificaciones de Windows. |
| `services/news.py` | Decide cuándo se descarga cada fuente de noticias y qué se conserva. |
| `services/news_feeds.py` | Descarga y lee las fuentes. |
| `services/news_rules.py` | Clasifica y puntúa los titulares y elige los destacados. |
| `services/news_terms.py` | Listas de palabras y pesos de esas reglas. |
| `frontend/src/` | Interfaz, descrita en [su README](frontend/README.md). |
| `tests/` | Tests del backend y de las reglas de noticias. |

Cada capa solo usa las que tiene debajo: rutas, casos de uso, servicios, proveedores y dominio. `tests/test_arquitectura.py` lo comprueba.

- **Cambios en la base de datos.** Un cambio en `database.py` necesita su archivo en `migraciones/versions/`; `tests/test_migraciones.py` falla si falta. Al arrancar se aplican los pendientes, con una copia previa: o se completan todos o la base queda como estaba.
- **Libro de movimientos.** La base no guarda posiciones, solo movimientos: compra, venta, traspaso, aportación, retirada, corrección y anulación. `dominio/libro.py` calcula con ellos lo que queda de cada compra y el beneficio de cada venta. Un movimiento guardado no se cambia: se corrige o se anula con otro. Solo se borran al vaciar la papelera o al restaurar una copia.
- **Carteras.** Los datos privados llevan el identificador de su cartera. `portfolio_session` y `write_session` (`database.py`) añaden el filtro a cada consulta, y leerlos sin cartera da error. De momento la aplicación solo usa una. Los precios son comunes.
- **Copia JSON.** Lleva el libro completo (`"format": 3`). Las copias de versiones anteriores se convierten al restaurarlas.
- **Importes y cantidades.** Se guardan y se calculan como decimales exactos, no como `float`. `dominio/decimales.py` fija los decimales y el redondeo.
- **Contrato con la página.** El servidor calcula todas las cifras de la cartera y la página las muestra; en ella solo quedan las estimaciones de una compra o una venta mientras se escriben. Tras cambiar `schemas.py` o `respuestas.py`, ejecuta `venv\Scripts\python generar_tipos.py`; `tests/test_contrato.py` falla si falta.
- **Datos antiguos en pantalla.** Cada compra y cada saldo lleva una `version`, que cambia con cualquier operación sobre él. Quien lo modifica envía la que tenía delante; si ya no es la actual, el servidor responde 409 y no toca nada.
- **Fuentes externas.** Un proveedor devuelve cada precio con su moneda, fuente y hora, y si es solo una referencia. No conoce la base ni decide qué precio vale. Se identifica como `InvestmentTracker`, no como un navegador.
- **Cambio USD/EUR.** Se renueva en segundo plano. Si nunca se ha podido consultar, se usa 0,92 y la página lo avisa.
- **Precios anómalos.** Si el precio de una skin en un mercado baja más de un 85 % o sube en la misma proporción (×6,7), se mantiene el anterior hasta que otro mercado lo confirme. Si no hay otro, basta con una lectura parecida al menos 30 minutos después. La primera lectura también se contrasta.
- **Precios antiguos de CSFloat.** Si nadie vende una skin allí durante 7 días, se valora con otro mercado que tenga un precio reciente.
- **Acceso desde otros dispositivos.** El servidor solo escucha en `127.0.0.1`. Lo que llega a través de Tailscale se reconoce por las cabeceras del proxy y necesita la clave; las peticiones con origen en otra web se rechazan.

## Desarrollo

`iniciar_app.bat` arranca el backend con recarga automática y Vite en `http://localhost:5173`.

```
venv\Scripts\python -m unittest
cd frontend
npm run lint
npm test
npm run build
```

Los tests del backend usan una base temporal y no llaman a servicios externos. GitHub ejecuta los cuatro comandos en cada push y pull request a `main`.

## Qué no se sube

`.gitignore` excluye la base de datos, `backups/`, `cache/`, `.env`, los CSV, las copias JSON y los registros.
Antes de publicar cambios, revisa con `git status` que no aparezca ninguno.
