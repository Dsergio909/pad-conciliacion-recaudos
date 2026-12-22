# Reglas de validación y clasificación

Estas reglas se escriben una sola vez, aquí. Las aplican el flujo de PAD (`flujo/DISENO_ACCIONES.md`), el SQL (`sql/conciliar.sql`) y el oráculo (`verificar.py`). Los datos son ficticios.

## 1. Archivo por archivo (subflujos Preparar y Leer_y_validar)

Los extractos se procesan en orden de nombre. Un archivo que no pasa una de estas reglas no se lee: va a `cuarentena\` (salvo el bloqueado) y su motivo queda en `salida\cuarentena_<fecha>.csv` y en la columna `error` de la bitácora. El flujo sigue con el siguiente. `salida\cuarentena_<fecha>.csv` se escribe de nuevo, con su encabezado `archivo;motivo`, en cada corrida: muestra la cuarentena de esa corrida.

| Orden | Regla | Si falla |
|---|---|---|
| 1 | El archivo se puede abrir para leer (nadie lo tiene bloqueado) | `archivo_bloqueado`. Se deja en `entrada\` (no se puede mover un archivo bloqueado) y entra en la próxima corrida. Ojo: si es con la misma fecha de corte, esa corrida reemplaza la salida anterior (README, «Limitaciones conocidas») |
| 2 | Su huella SHA-256 no está en `control\procesados.csv` ni salió antes en esta misma corrida (la huella cuenta desde que se calcula, aunque ese primer archivo termine en cuarentena: dos extractos vacíos iguales son uno en cuarentena y otro repetido) | Se mueve a `procesados\` con el sufijo `_repetido` y cuenta en `archivos_repetidos`. No es un error: es la idempotencia |
| 3 | El nombre empieza por `BANCO_UNO_`, `BANCO_DOS_` o `BANCO_TRES_` | `banco_desconocido` |
| 4 | Se puede leer con la codificación de su banco (`docs/formatos_bancos.md`). Banco Tres viene en Windows-1252, que «lee» casi cualquier byte: si trae BOM de UTF-8 o tildes que son UTF-8 válido, alguien lo guardó en UTF-8 y tampoco pasa | `codificacion_invalida` |
| 5 | Trae encabezado y al menos una fila con datos | `archivo_vacio` |
| 6 | El encabezado es exactamente el de su banco, en el mismo orden | `encabezados_distintos` |

## 2. Fila por fila (subflujo Leer_y_validar)

Todo se lee como texto y se normaliza con acciones de texto. Nunca se usa la configuración regional de Windows para leer una cifra o una fecha. Se aplica la primera regla que falla; la fila va a `salida\rechazos_<fecha>.csv` con su motivo y con los valores tal como venían, con el apóstrofo del §5 si empiezan como una fórmula (el flujo la anota primero en `trabajo\rechazos.csv` y Publicar la copia a `salida\`).

| Orden | Campo | Regla | Motivo si falla |
|---|---|---|---|
| 0 | Fila | Tiene las 7 columnas de su banco | `fila_mal_formada` |
| 1 | Fecha | Cumple el patrón de su banco y es una fecha real (31/02 no existe) | `fecha_invalida` |
| 2 | Monto | Después de normalizar (abajo) cumple `^\d+(,\d{1,2})?$`. Un signo menos, letras o el campo vacío no pasan | `monto_invalido` |
| 3 | Monto | No es cero | `monto_cero` |
| 4 | Moneda | Sin espacios y en mayúsculas es `COP` o `USD` | `moneda_invalida` |
| 5 | Referencia | Quitando TODOS los espacios y pasando a mayúsculas, está vacía o cumple `^FAC-\d{6}$` | `referencia_invalida` |

**Normalizar el monto** (queda «entero,dd», con coma decimal y 2 decimales):

- Banco Uno: se quitan los puntos de miles. Solo valen en grupos de 3 (`^\d{1,3}(\.\d{3})+(,\d{1,2})?$`, por ejemplo `1.500.000,00`). Un punto en otro lugar (`1500.50`, `1.5`, `1.50,00`), que es lo que deja un CSV guardado desde un Excel con otra configuración regional, no se adivina: `monto_invalido`.
- Banco Dos: si el texto es `^\d{1,3}(\.\d{3})+$` (por ejemplo `7.316.000`), los puntos son de miles y se quitan. Si no, el punto es decimal y se cambia por coma. Ojo: un `1.500` de Banco Dos se lee como mil quinientos. Banco Dos siempre manda 2 decimales, así que el caso real no se confunde.
- Banco Tres: ya viene con coma decimal y sin miles.
- Al final se completan los decimales: `1500` queda `1500,00` y `1500,5` queda `1500,50`.

Una referencia vacía NO es un rechazo: el movimiento entra y queda `SIN_REFERENCIA`, porque la plata sí llegó y alguien tiene que buscar de quién es.

Hay un motivo más que no se decide aquí sino en Conciliar, porque necesita la TRM: `sin_trm` (§3).

## 3. Conciliación (subflujo Conciliar, `sql/conciliar.sql` y `sql/sin_trm.sql`)

**TRM.** Solo para movimientos en USD. La TRM de una fecha es la del registro con `vigenciadesde <= fecha <= vigenciahasta`, nunca «la de la fecha exacta»: el registro del sábado 28-nov-2026 cubre hasta el lunes 30-nov. Se pide a la API de datos.gov.co con `reintentos_trm` intentos. Si no responde, se usa `datos\trm_cache.csv` y cada fila en USD queda con `trm_origen` = `TRM de caché`. Si responde, se compara con el caché y la diferencia queda en `salida\cuadre_trm_<fecha>.csv` (debe ser 0: la TRM histórica no cambia). **Pago en USD sin TRM vigente.** Si un pago en USD cae en una fecha que no cubre ningún registro (fuera del rango de `url_trm` o del caché), se rechaza **solo esa fila** con el motivo `sin_trm` y la corrida sigue con las demás. Nunca se inventa una tasa; se arregla ampliando el rango de la consulta y volviendo a correr ese extracto.

- `sql/conciliar.sql` la deja por fuera y `sql/sin_trm.sql` la lista; el flujo la anexa a `trabajo\rechazos.csv` y la pasa de aceptadas a rechazadas en la bitácora.
- La fila rechazada no cuenta para nada más: no suma a su factura y no vuelve `DUPLICADO` a otra fila con el mismo banco e `id_transaccion` (es como si no hubiera llegado, igual que cualquier fila rechazada).
- Como ya pasó las reglas del §2, va a los rechazos con sus valores normalizados (fecha dd/mm/aaaa, monto «entero,dd», moneda y referencia en mayúsculas), no tal como venían en el extracto.
- Queda anotada en `Avisos`, así que la corrida termina `OK_CON_AVISOS`.

Antes de este cambio, una sola fila así dejaba la consulta entera sin resultado y la corrida en `FALLO`.

**Monto en pesos.** `monto_cop = Int(monto × TRM + 0,5)` para USD y `Int(monto + 0,5)` para COP. Es redondeo a peso, mitad hacia arriba, igual en Jet SQL y en Python.

**Duplicado.** Dos filas con el mismo banco y el mismo `id_transaccion`, aunque lleguen en extractos de días distintos, siempre que los dos entren en la misma corrida (el flujo no guarda los movimientos de corridas anteriores). La primera (en orden de archivo y de fila) cuenta; las demás quedan `DUPLICADO` y no suman a ninguna factura. Un `id_transaccion` vacío no se compara con nada (en Jet SQL `NULL = NULL` es falso): esa fila nunca es `DUPLICADO`.

**Total por factura.** Se suman los `monto_cop` de todos los movimientos no duplicados con esa referencia (un cliente puede pagar en dos o tres partes, desde bancos distintos).

**Tolerancia por factura** = `tolerancia_cop` + `tolerancia_usd_pct` % de lo pagado en USD (ya en pesos). Con `config.ejemplo.txt`: 100 pesos más el 1 % de lo que llegó en dólares. Por qué: el banco no convierte a la TRM exacta del día, usa su propia tasa, y la diferencia en un pago de varios millones puede ser de miles de pesos. En COP la tolerancia de 100 pesos solo absorbe redondeos.

| Estado | Regla (en este orden) |
|---|---|
| `DUPLICADO` | El mismo (banco, `id_transaccion`) ya apareció antes |
| `SIN_REFERENCIA` | No trae referencia, o la referencia no existe en la cartera abierta |
| `EXACTA` | \|total pagado − saldo\| ≤ tolerancia |
| `PARCIAL` | total pagado < saldo − tolerancia |
| `SOBREPAGO` | total pagado > saldo + tolerancia |

El estado de la factura lo heredan todos sus movimientos: si una factura se pagó en dos partes y las dos juntas cuadran, las dos filas quedan `EXACTA`.

Nada de mediana ni de funciones que Jet SQL no tenga. Si un día hace falta una cifra que no sale con SQL simple, se calcula en el oráculo, no en el flujo.

## 4. Bitácora (`control\bitacora.csv`, separador `;`, una fila por corrida)

| Columna | Qué cuenta |
|---|---|
| `archivos_leidos` | Extractos que pasaron las reglas de archivo y se leyeron |
| `archivos_repetidos` | Extractos con una huella ya procesada |
| `archivos_cuarentena` | Extractos en cuarentena, incluido el bloqueado |
| `filas_leidas` | Filas de datos de los archivos leídos = aceptadas + rechazadas (las `sin_trm` cuentan como rechazadas) |
| `exactas` … `duplicados` | Movimientos por estado |
| `trm_origen` | `API`, `TRM de caché`, o vacío si no se concilió nada |
| `estado` | `OK`, `OK_CON_AVISOS` (hubo cuarentena, repetidos, TRM de caché o filas `sin_trm`) o `FALLO` |
| `error` | Motivos de cuarentena, o el mensaje de `Get last error` si la corrida falló |

Si la corrida no lee ningún archivo (escenario `repetido`), no se reescriben la conciliación, los rechazos, el Excel ni el resumen HTML (queda el de la corrida anterior), y `trm_origen` queda vacío porque no se concilia nada: la bitácora anota la corrida con 0 filas. `salida\cuarentena_<fecha>.csv` sí se reescribe, porque es la de esa corrida.

## 5. Textos de los extractos que parecen una fórmula

Un texto que viene del extracto y sale tal cual en un CSV o en el Excel puede empezar por `=`, `+`, `-`, `@`, un tabulador o un retorno. Excel lo tomaría como una fórmula al abrir el archivo. Ese texto sale con un apóstrofo `'` adelante: `=HIPERVINCULO(…)` sale `'=HIPERVINCULO(…)`.

- **Excepción:** un número con signo (todo el texto cumple `^[+-][0-9][0-9.,]*$`, como `-500,00` en el monto de un rechazo) no se toca. Es un número, no una fórmula. Los dígitos son solo `0` a `9`: un dígito de otro alfabeto (`-٣`, `+１`) no cuenta como número y el texto sale con `'`. Por eso las tres partes escriben `[0-9]` y no `\d`, que en Python y .NET acepta cualquier dígito Unicode.
- **Dónde se aplica:** `id_transaccion` y `descripcion` de la conciliación (lo hace `sql/conciliar.sql`, así que sale igual en el CSV y en la hoja `Detalle`), y la fecha, el monto, la moneda y la referencia de un rechazo, que van tal como venían (lo hace Leer_y_validar antes de anotar la fila en `trabajo\rechazos.csv`).
- **Nombres de archivo:** el nombre de un extracto también viene de afuera. Uno que no empieza por `BANCO_` (por ejemplo `=SUMA(1).csv`) va a cuarentena con `banco_desconocido`, y cualquiera puede quedar `archivo_bloqueado`. Ese nombre sale con `'` en la columna `archivo` de `salida\cuarentena_<fecha>.csv` (Preparar y Leer_y_validar) y, como `error` empieza con el primer aviso, la columna `error` de `control\bitacora.csv` pasa por la misma regla (Main). El archivo en la carpeta `cuarentena\` conserva su nombre. En el resumen HTML los avisos van escapados para HTML, no como celda.
- **Dónde no hace falta:** lo demás sale normalizado (fecha dd/mm/aaaa, monto «entero,dd», `COP` o `USD`, `FAC-000000`), también los rechazos `sin_trm` (§3). El `archivo` de la conciliación, de los rechazos y de `control\procesados.csv` siempre empieza por `BANCO_`: si no, el extracto no se habría leído.
- `trabajo\movimientos.csv` guarda el texto original: el `id_transaccion` tal como vino es el que decide un `DUPLICADO`. El apóstrofo se pone solo al sacar el dato.
- En el Excel el apóstrofo es el prefijo de texto: no se ve y la celda queda con el texto. Por eso el verificador compara la hoja `Detalle` sin él; en el CSV sí lo exige.
