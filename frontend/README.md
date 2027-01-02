# Interfaz de Investment Tracker

Página en React, TypeScript, Vite y Tailwind. La instalación y el uso de la aplicación están en el [README principal](../README.md).

## Estructura de `src`

| Carpeta o archivo | Contenido |
|---|---|
| `main.tsx`, `App.tsx` | Arranque, pestañas y carga de la cartera |
| `features/` | Una carpeta por área: `portfolio` (resumen), `assets` (listas y ficha), `contributions` (aportaciones), `transfers` (dónde está cada moneda y traspasos), `trash` (papelera), `alerts` y `news` |
| `components/` | Piezas comunes: cabecera, tablas, formularios, avisos, la ventana (`Modal.tsx`) y el hueco de los gráficos (`ChartSlot.tsx`) |
| `services/api.ts` | Llamadas a la API y clave de acceso |
| `types/api.ts` | Tipos de la API. Los genera `generar_tipos.py`: no se editan a mano |
| `types/investments.ts` | Tipos propios de la página |
| `utils/` | Formatos, orden de las tablas, estimación de una venta, saldo con el que se paga o se cobra y navegación (`navigation.ts`, sin React, y `useRoute.ts`) |

## Comandos

| Comando | Qué hace |
|---|---|
| `npm run dev` | Servidor de desarrollo en `http://localhost:5173`, con recarga al guardar |
| `npm run build` | Comprueba los tipos y compila en `dist/`, la carpeta que sirve el backend |
| `npm run build:demo` | Compila la demo de un solo archivo en `dist-demo/` |
| `npm test` | Pasa con Vitest los tests de las funciones y de las ventanas, sin navegador |
| `npm run lint` | Revisa el código con ESLint |
| `npm run preview` | Sirve `dist/` en `http://localhost:4173`, sin la API: solo para ver la compilación |

## Demo de un solo archivo

`demo/` contiene un servidor simulado (`servidor.ts`) y una copia de los cálculos del servidor (`cartera.ts`) que trabajan con una cartera inventada (`datos.json`). `main.tsx` los pone en lugar de la API y muestra la aplicación sin cambios.

`demo/grabar.py` graba esa cartera desde `demo.py` y una serie de operaciones hechas en el servidor de verdad (`esperado.json`). `cartera.test.ts` las repite y comprueba que las cifras coinciden. Hay que volver a grabar, desde la carpeta principal, si cambian los cálculos o lo que responde la API:

```
venv\Scripts\python frontend\demo\grabar.py
```

## Conexión con la API

Vite no hace de proxy; la página llama directamente a la API:

- En desarrollo, al puerto 8000 del mismo equipo. El backend solo admite la página desde el puerto 5173.
- Compilada, al mismo origen desde el que se ha abierto.

En desarrollo, `VITE_API_URL` cambia esa dirección. En la página compilada no sirve: la política de seguridad que envía `main.py` bloquea cualquier otro origen.
