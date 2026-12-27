# Investment Tracker

Aplicación local para seguir una cartera de criptomonedas y skins de CS2: valor en euros, ganancias y
pérdidas, evolución diaria, movimientos de precio, alertas, una ficha por activo con su precio
histórico y tus compras, y noticias que pueden afectar a tu cartera. Los datos se guardan en tu
ordenador, en una base SQLite que no se sube al repositorio.

Backend en FastAPI y SQLAlchemy; interfaz en React, Vite y Tailwind.

## Instalación (Windows)

1. Instala [Python 3.14](https://www.python.org/downloads/) (marca «Add python.exe to PATH») y [Node.js 24](https://nodejs.org/).
2. Clona el repositorio:

   ```
   git clone https://github.com/ivancapdea/investor-tracker.git
   ```

3. Ejecuta `instalar.bat`. Instala las dependencias, compila la interfaz y crea `.env`.
4. Abre la aplicación con `iniciar_app.vbs`. Se inicia en segundo plano en `http://localhost:8000`, con la cartera vacía.

Para cerrarla usa `detener_app.bat`. Tras descargar una versión nueva: `detener_app.bat`, `instalar.bat` e `iniciar_app.vbs`.

## Claves (opcional)

Se escriben en `.env` y se leen al arrancar:

| Variable | Para qué sirve |
|---|---|
| `CSFLOAT_API_KEY` | Precios de CSFloat. Sin ella, las skins usan Steam y otros mercados. |
| `STEAMWEBAPI_KEY` | Precios de más mercados de skins. |
| `APP_ACCESS_TOKEN` | Clave para entrar desde otros dispositivos. Vacía, la app solo responde en este equipo. |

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

## Copias de seguridad

Con la app abierta se guarda una copia al día en `backups/` y se conservan las 30 últimas. El menú «Exportar» indica cuándo se hizo la más reciente. También se guarda una antes de restaurar, de importar o de actualizar la base; esas no se borran.

Para volver a una de ellas: `detener_app.bat`, sustituye `inversiones.db` por el archivo elegido (con ese mismo nombre) e `iniciar_app.vbs`.

Están en el mismo disco que la base. Para protegerte de una avería, exporta de vez en cuando la copia completa y guárdala en otro sitio.

## Acceso desde el móvil

Con [Tailscale](https://tailscale.com/) en ambos dispositivos y `APP_ACCESS_TOKEN` definida:

```
tailscale serve --bg 8000
```

## Desarrollo

`iniciar_app.bat` arranca el backend con recarga automática y Vite en `http://localhost:5173`.

```
python -m unittest
cd frontend
npm run lint
npm run build
```

Los tests usan una base temporal y no llaman a servicios externos.

## Qué no se sube

`.gitignore` excluye la base de datos, `backups/`, `cache/`, `.env`, los CSV, las copias JSON y los registros.
Antes de publicar cambios, revisa con `git status` que no aparezca ninguno.
