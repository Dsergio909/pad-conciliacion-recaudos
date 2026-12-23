# Conciliación de recaudos con Power Automate for desktop

> **Corrió de verdad.** El 22-dic-2026 corrió en Power Automate para escritorio en 3 escenarios (`limpio`, `repetido` y `fallas`), con 0 diferencias contra lo esperado. Las cifras están en [Resultados de la corrida real](#resultados-de-la-corrida-real-22-dic-2026) y lo que falta por probar, en [Sin comprobar](#sin-comprobar).

**Herramientas:** Power Automate for desktop (RPA attended: un robot de software que corre en el PC con alguien presente) · Excel · SQL sobre archivos de texto (motor de Access) · Python y PowerShell para las pruebas.

Una distribuidora que vende a crédito recibe cada mañana los extractos de tres bancos, cada uno con su propio formato. Alguien los cruza a mano contra la cartera abierta para saber qué factura quedó pagada, cuál pagó de menos o de más y qué plata entró sin referencia. Es lento y se equivoca fácil: el mismo pago llega dos veces, una fecha no existe, un archivo viene vacío.

La empresa, los clientes, los bancos y los pagos son **ficticios**. La TRM sí es la oficial.

Así se hace hoy, a mano:

![Cruce manual en Excel, datos ficticios](docs/capturas/antes_cruce_manual.png)

## Qué hace

1. Lee los extractos de la carpeta de entrada y detecta el banco por el nombre del archivo.
2. Separa los archivos repetidos por su huella SHA-256, para no contar dos veces un extracto que el banco reenvió.
3. Pone en cuarentena los archivos que no se pueden leer (vacíos, con columnas cambiadas o bloqueados) y sigue con los demás.
4. Valida cada fila: fecha real, monto mayor que cero, moneda COP o USD y referencia con forma de factura. Las filas malas van a un archivo de rechazos con su motivo.
5. Pasa los pagos en dólares a pesos con la TRM vigente de su fecha, que baja de datos.gov.co. Si la API no responde, usa una copia guardada y lo deja marcado. Si un pago en dólares cae en una fecha que ninguna TRM cubre, rechaza solo esa fila (`sin_trm`) y sigue con las demás.
6. Concilia con SQL: cada movimiento queda `EXACTA`, `PARCIAL`, `SOBREPAGO`, `SIN_REFERENCIA` o `DUPLICADO`.
7. Publica la conciliación en CSV, en Excel y en un resumen HTML, y anota la corrida en una bitácora, aunque algo haya fallado.

Las reglas exactas están en [docs/reglas.md](docs/reglas.md) y los formatos de cada banco en [docs/formatos_bancos.md](docs/formatos_bancos.md).

```mermaid
flowchart TD
    L[lanzar.ps1: prepara la carpeta y escribe el id de la corrida] --> M
    subgraph M[Main: dentro de un On block error]
      P[Preparar: carpetas, lista de extractos, huellas] --> V[Leer_y_validar: banco, archivo y filas]
      V --> C[Conciliar: TRM y SQL]
      C --> U[Publicar: CSV, Excel, resumen HTML]
    end
    P -->|huella ya procesada| R[procesados con sufijo _repetido]
    P -->|archivo bloqueado| Q[cuarentena: se queda en entrada]
    V -->|vacío, columnas cambiadas, codificación| Q2[cuarentena]
    V -->|fila mala| X[rechazos con su motivo]
    C -->|la API no responde después de los reintentos| K[TRM de la copia guardada, marcada]
    C -->|pago en USD sin TRM vigente| X
    M -->|siempre, también si falla| B[bitácora: OK, OK_CON_AVISOS o FALLO]
    B --> VF[verificar.py: lo compara todo contra el oráculo]
```

Este es el resumen que dejó el flujo en la corrida del 22-dic-2026, escenario `limpio`:

![Resumen de la conciliación que dejó Power Automate el 22-dic-2026, con datos ficticios](docs/capturas/resumen_corrida_1280.png)

En un celular, a 390 de ancho: [docs/capturas/resumen_corrida_390.png](docs/capturas/resumen_corrida_390.png).

## Cómo está comprobado

- **Un oráculo aparte.** [verificar.py](verificar.py) recalcula toda la conciliación en Python, sin SQL y sin Power Automate, desde los mismos archivos. Compara, fila por fila, el CSV, la hoja `Detalle` del Excel, los rechazos, la cuarentena y la bitácora que deja el flujo.
- **El SQL contra el oráculo.** [herramientas/probar_sql.ps1](herramientas/probar_sql.ps1) corre [sql/conciliar.sql](sql/conciliar.sql) y [sql/sin_trm.sql](sql/sin_trm.sql) con la misma cadena de conexión que usa el flujo (`flujo/robin/Conciliar.txt`). Resultado en [resultados/probar_sql.txt](resultados/probar_sql.txt): 512 filas del SQL contra 512 del oráculo, 0 diferencias, y 1 pago en dólares sin TRM vigente, el mismo que rechaza el oráculo. Además corre 12 movimientos de casos borde que los datos de ejemplo no tocan (la tolerancia justo en el límite y un peso por fuera, en pesos y en dólares; el mismo movimiento en el extracto de otro día; el mismo id en otro banco; ids vacíos; un pago en dólares sin TRM seguido del mismo id en pesos; descripciones e ids que empiezan como una fórmula de Excel, que salen con un apóstrofo adelante; descripciones con comillas, también una sin cerrar): 11 conciliados y 1 rechazado, 0 diferencias. La misma prueba confirma que el `schema.ini` (el archivo que le dice al motor de Access el formato de cada columna) manda sobre la configuración regional de Windows.
- **Aceptadas = conciliadas.** `verificar.py` compara las filas aceptadas con las del CSV de salida, una por una (archivo y línea), y revisa que cuadren con lo conciliado en la bitácora. Así se ve también una fila que se pierde mientras otra sale dos veces. No mira si el estado de cada pago está bien. Ese control no usa el oráculo, así que sirve con cualquier extracto: `py -3.12 verificar.py --control-filas` mira la última corrida de la bitácora. Lo agregué porque una comilla sin cerrar al comienzo de una descripción hacía que el SQL perdiera las filas de abajo sin avisar. Con la comilla en la fila 100, leía 99 de las 512. Ya está arreglado en [sql/schema.ini](sql/schema.ini) para los extractos, y [corrió dentro de Power Automate](#la-comilla-dentro-de-power-automate): 512 de 512. Para la cartera hay un freno aparte: ver [Limitaciones conocidas](#limitaciones-conocidas).
- **Pruebas con `unittest`** ([resultados/unittest.txt](resultados/unittest.txt)): que el generador de datos dé siempre lo mismo, que cada una de las 13 fallas sembradas exista y termine como se espera, que el oráculo coincida con la verdad del generador, que el verificador encuentre diferencias sembradas a propósito en los tres escenarios (un monto cambiado, una fila de más o de menos, la bitácora mal, la TRM con el origen equivocado, un rechazo cambiado, un archivo que no llegó a cuarentena) y que no haya datos personales en el repo, tampoco en los metadatos del Excel. En GitHub Actions corren solo estas pruebas de Python: el SQL necesita el motor de Access de Windows y el flujo necesita Power Automate for desktop.
- **El texto de los subflujos, sin abrir PAD.** [herramientas/validar_robin.py](herramientas/validar_robin.py) revisa los archivos de `flujo/robin/`: bloques cerrados, sangría, que cada acción y cada parámetro estén en [flujo/CATALOGO_ACCIONES.md](flujo/CATALOGO_ACCIONES.md) (firmas leídas de la instalación de PAD), que cada variable exista antes de usarse, que los subflujos llamados existan, que lo que entra a PowerShell vaya escapado, que no haya rutas ni datos personales y que el archivo esté en CRLF (el fin de línea de Windows, el que usa PAD al copiar). Su prueba siembra errores en copias y comprueba que los atrapa. No dice si PAD acepta el texto: eso lo mostró la corrida del 22-dic-2026. Después se comparó lo que ejecutó PAD con `flujo/robin/`: los cuatro subflujos tienen 0 líneas distintas, sin contar sangrías ni líneas vacías.

Las 13 fallas sembradas están en [esperado/casos.csv](esperado/casos.csv): movimiento duplicado, monto con punto de miles, fecha 31/02, referencia con espacios o en minúscula, pago parcial, sobrepago, pago en dólares, archivo vacío, columnas cambiadas, archivo en Windows-1252 con tildes, archivo repetido, archivo bloqueado y pago en dólares de una fecha sin TRM vigente.

## De dónde sale la TRM

- **Conjunto:** «Tasa de Cambio Representativa del Mercado- TRM» (`32sa-8pi3`), publicado por la Superintendencia Financiera de Colombia en [datos.gov.co](https://www.datos.gov.co/resource/32sa-8pi3.json).
- **Licencia:** [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). La copia guardada [datos/trm_cache.csv](datos/trm_cache.csv) lleva la consulta exacta, la fecha y hora en que se bajó (12-dic-2026) y su aviso en [datos/LICENCIA_TRM.md](datos/LICENCIA_TRM.md).
- **Ojo con el fin de semana:** la TRM de una fecha es la del registro que la cubre (`vigenciadesde <= fecha <= vigenciahasta`). El registro del sábado 28-nov-2026 vale 3.498,46 y cubre hasta el lunes 30-nov, así que un pago del lunes usa ese valor.

## Cómo reproducirlo

Necesitas Windows, Excel de 64 bits, Python 3.12 y Power Automate for desktop.

El SQL corre con el proveedor `Microsoft.ACE.OLEDB.16.0` de 64 bits. Suele venir con Office de 64 bits; si no, con el Microsoft Access Database Engine 2016 Redistributable de 64 bits. Si falta, `probar_sql.ps1` se detiene con `PROBAR_SQL: FALLO · falta el proveedor …`.

```powershell
git clone <este repo>
cd pad-conciliacion-recaudos
py -3.12 -m unittest discover -s pruebas -t .     # pruebas de Python
powershell -NoProfile -ExecutionPolicy Bypass -File .\herramientas\probar_sql.ps1   # el SQL contra el oráculo
```

El `-ExecutionPolicy Bypass` es porque Windows, recién instalado, no deja correr scripts de PowerShell; así vale solo para ese comando y no cambia nada del PC.

Para el flujo:

1. Instala Power Automate for desktop desde la Microsoft Store y entra con tu cuenta.
2. Crea el flujo `PAD_Conciliacion_Recaudos` con los subflujos `Preparar`, `Leer_y_validar`, `Conciliar` y `Publicar`, y pega su texto siguiendo [flujo/GUIA_PEGAR.md](flujo/GUIA_PEGAR.md). El diseño, acción por acción, está en [flujo/DISENO_ACCIONES.md](flujo/DISENO_ACCIONES.md).
3. Copia `config.ejemplo.txt` a `config.txt` y cambia `{REPO}` por la carpeta del repo. En `Main`, `RutaConfig` debe apuntar a ese `config.txt`. En `build_pad` pon la versión de tu Power Automate (Ayuda > Acerca de): es la que sale en la bitácora y al pie del resumen.
4. Corre `powershell -NoProfile -ExecutionPolicy Bypass -File .\lanzar.ps1 -Escenario limpio`, después con `-Escenario repetido` y con `-Escenario fallas`. El lanzador revisa que la cartera no tenga comillas sueltas, prepara la carpeta `demo\`, abre el flujo, espera la fila de la bitácora y corre el verificador.

Power Automate pide confirmar cada vez que un flujo se abre desde un enlace. Ese aviso se deja encendido: Microsoft advierte que apagarlo es un riesgo de seguridad. Tampoco hay una tarea programada: lanzar el flujo es decisión de quien lo usa.

Build (número de versión) de Power Automate con que se probó: 11.2612.152.0 (Microsoft Store), el 22-dic-2026. Antes, el 14-dic-2026, con la 11.2611.215.0. Un flujo hecho en una versión más nueva puede no abrir en una más vieja.

## Resultados de la corrida real (22-dic-2026)

Power Automate para escritorio 11.2612.152.0, Windows en es-CO, lanzado con `lanzar.ps1`. Fuente: la bitácora de cada corrida (`demo\control\bitacora.csv`, que queda en el PC donde corrió y no está en el repo; de ahí sale la columna TRM) y los informes [resultados/verificacion_20261204_limpio.md](resultados/verificacion_20261204_limpio.md), [_repetido.md](resultados/verificacion_20261204_repetido.md) y [_fallas.md](resultados/verificacion_20261204_fallas.md). Los tres dieron 0 diferencias contra lo esperado.

| Escenario | Archivos leídos | Repetidos | En cuarentena | Filas leídas | Aceptadas | Rechazadas | Exactas | Parciales | Sobrepagos | Sin referencia | Duplicados | TRM |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `limpio` | 15 | 1 | 2 | 539 | 512 | 27 | 410 | 30 | 15 | 45 | 12 | API |
| `repetido` | 0 | 16 | 2 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | vacía en la bitácora |
| `fallas` | 14 | 1 | 3 | 509 | 483 | 26 | 386 | 31 | 15 | 40 | 11 | caché (la API no respondió en 2 intentos) |

La primera corrida (12-dic-2026, escenario `limpio`) había terminado en `FALLO`: contó la línea vacía del final de cada extracto como una fila y no pudo leer las fechas de la TRM. Se corrigieron en el texto de `flujo/robin/` (ver `flujo/DISENO_ACCIONES.md`) y la corrida del 14-dic lo confirmó. Ese día se cambiaron `Leer_y_validar` y `Publicar`, y el 22-dic se volvieron a correr los tres escenarios con el texto nuevo: las cifras de la tabla salieron iguales. Los informes enlazados son de la última corrida de ese día, a las 7:25 p. m., ya con el arreglo de la comilla.

### La comilla, dentro de Power Automate

Después de los tres escenarios corrí el flujo otra vez con el extracto dañado a propósito: en `BANCO_DOS_FICTICIO_20261202.csv`, la descripción del pago de `FAC-000259` pasó de `Pago recibido` a `"Pago recibido`, con la comilla sin cerrar. Es la misma comilla que antes del arreglo dejaba al SQL en 99 filas.

- Salieron 512 aceptadas, 512 conciliadas y 512 en el CSV, comparadas una por una.
- Contra la corrida `limpio`, en el CSV cambia una sola línea, y en el Excel una sola celda de datos: esa descripción. Lo demás que cambia es el id y la hora de la corrida.
- Power Automate escribe la comilla en el CSV como `"""Pago recibido"`, que es la forma normal de guardarla. En el Excel se ve `"Pago recibido`.

La salida del verificador y la línea están en [resultados/prueba_comilla_20261222.md](resultados/prueba_comilla_20261222.md).

## Sin comprobar

- **La comilla se probó dentro de Power Automate en un solo caso:** una fila aceptada de Banco Dos. Las de Banco Uno y Banco Tres pasan por el mismo archivo y la misma consulta, pero no las corrí en PAD.
- **Lo que se pegó en PAD no es el `Main.txt` del repo tal cual.** Los subflujos se corrieron con los nombres genéricos `Subflow_1` a `Subflow_4`, y el `Main` pegado los llama por esos nombres (`CALL Subflow_1` a `CALL Subflow_4`); el del repo los llama `Preparar`, `Leer_y_validar`, `Conciliar` y `Publicar`. Además, el pegado tenía la ruta de `config.txt` escrita a mano y los formatos de fecha de inicio y fin sin barras (`dd/MM/yyyy HH:mm:ss`); el del repo usa `{REPO}` y `dd\/MM\/yyyy HH\:mm\:ss`. El `Main.txt` del repo, tal cual, no se ha pegado ni corrido, ni los subflujos con sus nombres reales.
- El resumen HTML y las hojas `Resumen` y `Rechazos` del Excel no tienen revisión automática: el verificador solo compara la hoja `Detalle`. Los de la mañana del 22-dic-2026 los revisó a ojo la IA, en imágenes sacadas de los archivos: el HTML de `limpio` (también a 390 de ancho) y de `fallas`, y el Excel de `limpio`. Los de la noche se compararon con esos: en el HTML y en el Excel solo cambian el id, la hora y, en el HTML, la versión de Power Automate. Las cifras son las de la bitácora, los 27 rechazos salen con su motivo y no hay marcadores sin llenar, celdas con error ni textos cortados. De las 512 filas de `Detalle` se miró la primera página.
- Power Automate en la nube y su equivalente ([docs/equivalente_nube.md](docs/equivalente_nube.md)): no se construyó ni se corrió.
- Caminos que los tres escenarios no recorren, aunque su texto ya corrió: un encabezado con `;` en Banco Dos o Tres, un archivo que queda bloqueado entre Preparar y su lectura, que Excel no abra, que «Handle flow terminating errors» (marcado a mano) atrape un error que sale de un subflujo, y el flujo en un Windows con otra configuración regional.
- Que dentro de PAD el `'` que se pone a los textos que parecen fórmula quede igual que fuera de PAD: ningún extracto de ejemplo trae una fórmula, así que la corrida no lo tocó (los casos borde de `probar_sql.ps1` sí, fuera de PAD).

## Limitaciones conocidas

Casos que los datos de ejemplo no traen y que el flujo no resuelve:

- **Repetir la corrida con la misma fecha de corte reemplaza la salida anterior.** Los nombres llevan solo la fecha (`conciliacion_20261204.csv`). Si un extracto quedó bloqueado y entra en la corrida siguiente, esa salida trae solo lo nuevo: en el escenario `fallas` serían 29 filas en vez de las 483 de antes. Qué hacer: guarda una copia de la carpeta `salida\` antes de repetir.
- **El flujo no recuerda lo pagado en corridas anteriores.** Compara los pagos de la corrida con el saldo que traiga la cartera. Por eso la cartera tiene que llegar actualizada cada día, con los pagos anteriores ya descontados. Si no, la segunda parte de un pago sale `PARCIAL`. Por lo mismo, un movimiento repetido se marca `DUPLICADO` solo si los dos llegan en la misma corrida.
- **El flujo no avisa si faltan filas.** El control «aceptadas = conciliadas» está en `verificar.py`, no dentro de Power Automate. `lanzar.ps1` lo corre al final; si abres el flujo a mano, hay que correrlo aparte.
- **Una comilla suelta en la cartera puede hacer que el SQL pierda facturas sin avisar.** Con `lanzar.ps1` o `verificar.py` ya no pasa en silencio: si un renglón tiene un número impar de comillas, el primero no abre el flujo, el segundo falla, y los dos dicen la línea y qué hacer. Si corres el flujo a mano desde Power Automate y no lo verificas después, sí puede pasar: los subflujos no cambiaron.
- Una comilla sin cerrar en una fila **rechazada** pasa tal cual a los rechazos. La hoja `Rechazos` del Excel sale de leer ese archivo como CSV, así que ahí podrían juntarse filas (deducido del código, sin comprobar).
- Un `;` dentro de un campo de Banco Dos o Tres agrega una columna de más en los archivos de trabajo (`trabajo\movimientos.csv` y `trabajo\rechazos.csv`), que usan `;` como separador. Qué hace el SQL con esa fila está sin comprobar.
- Si la API de la TRM responde con una lista vacía (`[]`), el flujo la toma como respuesta buena: los pagos en dólares salen `sin_trm` y el aviso los cuenta, pero el origen queda como API y no como caché.
- El oráculo distingue mayúsculas en el id de transacción (`U26-1` y `u26-1` son distintos); el motor de Access podría no distinguirlas. Sin comprobar: ningún id de ejemplo difiere solo en mayúsculas.
- Si un extracto de Banco Tres queda bloqueado entre Preparar y su lectura, el script de PowerShell falla, el archivo se anota como `codificacion_invalida` y moverlo a `cuarentena\` falla, así que la corrida terminaría en `FALLO` (deducido del código, sin comprobar).

## Lo que todavía no

- Los subflujos son texto para pegar en Power Automate ([flujo/robin/](flujo/robin/)); `herramientas/validar_robin.py` rechaza las trampas que ya fallaron en la corrida del 12-dic-2026. El SQL, el verificador, las plantillas y el lanzador se probaron además por su lado, fuera de PAD.
- Corre en un solo PC, con alguien presente, a mano o con el lanzador. Power Automate en la nube dejó de aceptar cuentas personales el 26-jul-2025 (Microsoft, learn.microsoft.com/en-us/power-platform/important-changes-coming, consultado el 14-dic-2026), así que aquí no hay disparadores en la nube, aprobaciones, Copilot, historial central ni ejecución desatendida. Que la nube exija entonces una cuenta de trabajo o de estudio es lo que la página da a entender («Work or school accounts offer…» como motivo y reemplazo), pero no lo dice con esas palabras: **sin comprobar**. Cómo sería en la nube está en [docs/equivalente_nube.md](docs/equivalente_nube.md), sin comprobar.
- No manda correo: el aviso es el resumen HTML.
- La letra del resumen es Segoe UI; la que define la guía de estilo (Source Sans 3) todavía no está en el repo.

Por qué se hizo así (escritorio y no nube, SQL, todo leído como texto, un oráculo aparte): [docs/decisiones.md](docs/decisiones.md).

## Qué hay en el repo

| Carpeta | Qué tiene |
|---|---|
| `datos/` | El generador de datos ficticios, los extractos de ejemplo, la cartera y la copia de la TRM |
| `esperado/` | La verdad del generador: conciliación esperada, resumen y las 13 fallas |
| `sql/` | La consulta de conciliación y la de los pagos sin TRM, comentadas línea por línea, y su `schema.ini` |
| `flujo/` | El diseño del flujo acción por acción, el texto de cada subflujo para pegar en PAD (`robin/`), el catálogo de acciones y la guía para pegarlo |
| `plantillas/` | La plantilla de Excel y el resumen HTML |
| `herramientas/` | Preparar la carpeta de la demo, probar el SQL y el lanzador, crear la plantilla y quitarle los metadatos, leer el Excel |
| `pruebas/` | Pruebas con `unittest` |
| `resultados/` | Lo que dejaron las pruebas: `unittest`, el SQL contra el oráculo y los informes del verificador de la corrida del 22-dic-2026 |
| `docs/` | Reglas, formatos de los bancos, decisiones, el equivalente en la nube y la guía de estilo |
| `revision/` | Un script para pedirle una segunda opinión a una IA local |

## Sobre cómo lo hice

El código, el SQL y el diseño del flujo los hizo Claude (IA) conmigo. Yo definí el problema, las reglas y los casos de falla, y revisé los resultados. Las pruebas están para que nada de esto dependa de creerme.

## Licencia

- Código y plantillas: [MIT](LICENSE).
- `datos/trm_cache.csv`: datos de la Superintendencia Financiera de Colombia en datos.gov.co, bajo [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/), no bajo MIT.
