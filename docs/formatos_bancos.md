# Formatos de los extractos (bancos FICTICIOS)

Los tres bancos son inventados. Cada uno manda su extracto diario con un formato distinto, como pasa en la vida real. El banco se reconoce por el comienzo del nombre del archivo. Todos los archivos traen `FICTICIO` en el nombre y una columna `origen` con el valor `FICTICIO`.

| | Banco Uno | Banco Dos | Banco Tres |
|---|---|---|---|
| Nombre del archivo | `BANCO_UNO_FICTICIO_AAAAMMDD.csv` | `BANCO_DOS_FICTICIO_AAAAMMDD.csv` | `BANCO_TRES_FICTICIO_AAAAMMDD.csv` |
| Separador | punto y coma `;` | coma `,` | tabulador |
| Codificación | UTF-8 con BOM | UTF-8 sin BOM | Windows-1252 (ANSI), con tildes en la descripción |
| Encabezado (en este orden) | `fecha;valor;moneda;referencia;id_transaccion;descripcion;origen` | `Fecha Movimiento,Monto,Divisa,Ref Pago,Numero Operacion,Concepto,origen` | `FECHA`, `IMPORTE`, `MON`, `REFERENCIA`, `COMPROBANTE`, `DETALLE`, `origen` |
| Fecha | `dd/mm/aaaa` (`30/11/2026`) | `aaaa-mm-dd` (`2026-11-30`) | `dd-mm-aaaa` (`30-11-2026`) |
| Monto | punto de miles y coma decimal (`1.234.567,89`) | punto decimal sin miles (`1234567.89`); a veces llega con punto de miles (`7.316.000`) | coma decimal sin miles (`1234567,89`) |
| Moneda | `COP` o `USD` | `COP` o `USD` | `COP` o `USD` |
| Referencia | `FAC-000123`; puede venir vacía, con espacios o en minúscula | igual | igual |

## Cómo se lee cada uno en Power Automate for desktop

- **Banco Uno y Banco Dos:** `Read from CSV file` con Encoding UTF-8 (sirve con y sin BOM), Separator Semicolon o Comma, First line contains column names y todo como texto.
- **Banco Tres:** `Read from CSV file` no ofrece Windows-1252 (las opciones son System default, ASCII, Unicode, Unicode big-endian y UTF-8) y «System default» cambia de un PC a otro. Por eso un `Run PowerShell script` pasa el archivo a UTF-8 en `trabajo\` nombrando la página de códigos 1252, y se lee esa copia con Separator Tab.
- Si después de leer aparece el carácter de reemplazo (U+FFFD), el archivo no venía en la codificación de su banco: va a cuarentena como `codificacion_invalida`.

Cómo se normalizan los montos, las fechas y las referencias: `docs/reglas.md` §2.

## Archivos con fallas sembradas (en `datos/ejemplo/entrada/`)

| Archivo | Qué tiene |
|---|---|
| `BANCO_UNO_FICTICIO_20261201reenvio.csv` | copia exacta (misma huella) de `BANCO_UNO_FICTICIO_20261201.csv`: el banco lo mandó dos veces |
| `BANCO_DOS_FICTICIO_20261203_02.csv` | archivo vacío (0 bytes) |
| `BANCO_TRES_FICTICIO_20261202_02.csv` | columnas cambiadas: `IMPORTE` y `FECHA` en otro orden |
| `BANCO_DOS_FICTICIO_20261204.csv` | en el escenario `fallas`, `lanzar.ps1` lo deja bloqueado mientras corre el flujo |

La lista completa de las 13 fallas y su resultado esperado está en `esperado/casos.csv`.
