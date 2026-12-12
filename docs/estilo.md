# Guía de estilo: «Libro auxiliar»

Las salidas se ven como un libro contable impreso: papel blanco, tinta gris oscura, renglones y un sello. Se aplica al resumen HTML (`plantillas/resumen.html`), a la plantilla de Excel (`plantillas/plantilla_conciliacion.xlsx`, la crea `herramientas/crear_plantilla.ps1`) y a las imágenes del README.

## Colores

| Uso | Color |
|---|---|
| Fondo | blanco `#ffffff` |
| Tinta | grafito `#262626` |
| Renglones alternos | `#f4f4f1` |
| Reglas de 1 px | `#c9c9c2` |
| Único acento: títulos, fila de encabezado y sello «DATOS FICTICIOS» | violeta de sello `#4b2e83` |
| Conciliado (`EXACTA`) | `#2e7d32` |
| Diferencia (`PARCIAL`, `SOBREPAGO`, `SIN_REFERENCIA`, `DUPLICADO`, `TRM de caché`) | `#9a6700` |
| Rechazado | `#b3261e` |

Un estado siempre lleva su texto además del color: nadie tiene que adivinar por el color.

## Letra

- HTML: `"Source Sans 3", "Segoe UI", Arial, sans-serif`, con cifras tabulares (`font-variant-numeric: tabular-nums`). Los archivos woff2 de Source Sans 3 (licencia SIL OFL) todavía no están en el repo; mientras tanto se ve en Segoe UI.
- Excel: Segoe UI 10.

## Cifras

- A la derecha.
- Pesos sin decimales y con punto de miles: `2.588.000`.
- Monto original (pesos o dólares) con 2 decimales y coma decimal, tal como queda normalizado: `1250,00`. Todavía sin punto de miles en esta columna.
- Fechas `dd/mm/aaaa`.

## Composición

- Columnas con título claro. Nada centrado salvo el sello.
- Sin fondo oscuro, neón, degradados, sombras, tarjetas, pastillas, esquinas redondas, emojis, iconos de adorno, animaciones, letra serif de revista, naranja ni terracota.
