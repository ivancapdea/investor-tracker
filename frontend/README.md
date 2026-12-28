# Interfaz de Investment Tracker

Página en React, TypeScript, Vite y Tailwind. La instalación y el uso de la aplicación están en el [README principal](../README.md).

## Estructura de `src`

| Carpeta o archivo | Contenido |
|---|---|
| `main.tsx`, `App.tsx` | Arranque, pestañas y carga de la cartera |
| `features/` | Una carpeta por área: `portfolio` (resumen), `assets` (listas y ficha), `trash` (papelera), `alerts` y `news` |
| `components/` | Piezas comunes: cabecera, tablas, formularios y avisos |
| `services/api.ts` | Llamadas a la API y clave de acceso |
| `types/` | Tipos de los datos que se intercambian con la API |
| `utils/` | Formatos, orden de las tablas, mayores movimientos y navegación (`useRoute.ts`) |

## Comandos

| Comando | Qué hace |
|---|---|
| `npm run dev` | Servidor de desarrollo en `http://localhost:5173`, con recarga al guardar |
| `npm run build` | Comprueba los tipos y compila en `dist/`, la carpeta que sirve el backend |
| `npm test` | Pasa los tests de las funciones de `src/utils/` con Vitest |
| `npm run lint` | Revisa el código con ESLint |
| `npm run preview` | Sirve `dist/` en `http://localhost:4173`, sin la API: solo para ver la compilación |

## Conexión con la API

Vite no hace de proxy; la página llama directamente a la API:

- En desarrollo, al puerto 8000 del mismo equipo. El backend solo admite la página desde el puerto 5173.
- Compilada, al mismo origen desde el que se ha abierto.

En desarrollo, `VITE_API_URL` cambia esa dirección. En la página compilada no sirve: la política de seguridad que envía `main.py` bloquea cualquier otro origen.
