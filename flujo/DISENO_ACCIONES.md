# Diseño acción por acción del flujo `PAD_Conciliacion_Recaudos`

Es la guía para armar el flujo en Power Automate for desktop (PAD) y el plan B si el texto pegado de un subflujo falla. El texto de cada subflujo, listo para pegar, está en [`flujo/robin/`](robin/) y se pega siguiendo [GUIA_PEGAR.md](GUIA_PEGAR.md). Las firmas de las acciones que usa ese texto, y de dónde salió cada una, están en [CATALOGO_ACCIONES.md](CATALOGO_ACCIONES.md). Si este diseño y un `.txt` no dicen lo mismo, manda el `.txt`; las diferencias conocidas están al final («Cambios al escribir el texto»).

Los nombres de las acciones y de sus parámetros están en inglés, tal como salen en las páginas oficiales de referencia (consultadas el 12-dic-2026). Un nombre que no se pudo abrir en la página oficial dice **sin comprobar**.

| Grupo | Referencia oficial |
|---|---|
| Archivo | https://learn.microsoft.com/en-us/power-automate/desktop-flows/actions-reference/file |
| Carpeta | https://learn.microsoft.com/en-us/power-automate/desktop-flows/actions-reference/folder |
| Texto | https://learn.microsoft.com/en-us/power-automate/desktop-flows/actions-reference/text |
| Fecha y hora | https://learn.microsoft.com/en-us/power-automate/desktop-flows/actions-reference/datetime |
| Variables | https://learn.microsoft.com/en-us/power-automate/desktop-flows/actions-reference/variables |
| Base de datos | https://learn.microsoft.com/en-us/power-automate/desktop-flows/actions-reference/database |
| Web | https://learn.microsoft.com/en-us/power-automate/desktop-flows/actions-reference/web |
| Scripts | https://learn.microsoft.com/en-us/power-automate/desktop-flows/actions-reference/scripting |
| Excel | https://learn.microsoft.com/en-us/power-automate/desktop-flows/actions-reference/excel |
| Control del flujo | https://learn.microsoft.com/en-us/power-automate/desktop-flows/actions-reference/flowcontrol |
| Condicionales | https://learn.microsoft.com/en-us/power-automate/desktop-flows/actions-reference/conditionals |
| Ciclos | https://learn.microsoft.com/en-us/power-automate/desktop-flows/actions-reference/loops |
| Cuadros de mensaje | la página `actions-reference/messageboxes` respondió 404 el 12-dic-2026: **sin comprobar** |

## Reglas generales

- **Sin variables de entrada ni de salida.** Todo entra y sale por archivos. Si el flujo tuviera entradas, la consola las pediría en pantalla.
- **Una sola ruta escrita a mano:** `RutaConfig` en Main, que apunta al `config.txt` del repo. Es la única línea que se cambia al clonar en otro PC. Todas las demás rutas salen de `config.txt`.
- **Nada depende de la configuración regional.** Todo se lee como texto (`Read text from file`, y cada línea se parte con `Split text`), se normaliza con acciones de texto y se escribe como texto. Las fechas usan `Convert text to datetime` con formato propio (`Date is represented in custom format`). Nada pasa por `Convert JSON to custom object`, que vuelve DateTime las fechas del JSON: la respuesta de la TRM se lee como texto con regex. En un formato de fecha propio, `/` y `:` van con `\` adelante (`dd\/MM\/yyyy HH\:mm\:ss`): sin ella, .NET los cambia por el separador de fecha u hora de la configuración regional. `herramientas/validar_robin.py` rechaza las dos trampas.
- **Sin acciones de interfaz ni de imagen.** Solo archivos, texto, SQL, web service, Excel (instancia oculta) y PowerShell.
- **Sin `Run Python script`.** Python solo comprueba desde afuera (`verificar.py`).
- **Variables globales.** En PAD las variables de un subflujo se ven en todos los demás del mismo flujo; por eso los subflujos se pasan datos por variables con nombre fijo (tabla al final).

## Archivos que usa el flujo (bajo `raiz_demo`)

| Ruta | Quién la escribe | Formato |
|---|---|---|
| `entrada\*.csv` | `preparar_demo.ps1` (en producción, quien baja los extractos) | ver `docs/formatos_bancos.md` |
| `cartera\cartera_abierta.csv` | `preparar_demo.ps1` | `;`, UTF-8 con BOM |
| `control\corrida.txt` | `lanzar.ps1` | una línea: GUID de la corrida |
| `control\config_escenario.txt` | `preparar_demo.ps1` (solo escenario `fallas`) | clave=valor; gana sobre `config.txt` |
| `control\procesados.csv` | el flujo | `huella;archivo;id_corrida;fecha_proceso` |
| `control\bitacora.csv` | el flujo | columnas de `docs/reglas.md` §4 |
| `trabajo\schema.ini`, `trabajo\cartera_abierta.csv` | Conciliar (copia) | |
| `trabajo\movimientos.csv`, `trabajo\rechazos.csv`, `trabajo\trm.csv` | Leer_y_validar y Conciliar (Conciliar anexa a `rechazos.csv` los `sin_trm`) | `;`, UTF-8 con BOM, coma decimal, fechas dd/mm/aaaa (así se probó con `herramientas/probar_sql.ps1`) |
| `salida\conciliacion_<fecha>.csv`, `rechazos_<fecha>.csv`, `cuarentena_<fecha>.csv`, `cuadre_trm_<fecha>.csv`, `conciliacion_<fecha>.xlsx`, `resumen_<fecha>.html` | el flujo | `;` y formato español |

---

## 1. Subflujo `Main`

Lee la configuración, llama a los demás en orden y SIEMPRE escribe la fila de la bitácora.

| # | Acción | Parámetros | Produce | Si falla |
|---|---|---|---|---|
| 1 | `Set variable` | `RutaConfig` = la ruta del `config.txt` del repo | `RutaConfig` | |
| 2 | `Get current date and time` | Retrieve: Current date and time · Time zone: System time zone | `CurrentDateTime` → se guarda en `Inicio` con `Set variable` | |
| 3 | `Set variable` | `EstadoCorrida` = `OK` · `MensajeError` = vacío · `Avisos` = vacío · contadores en 0 (`ArchivosLeidos`, `ArchivosRepetidos`, `ArchivosCuarentena`, `FilasLeidas`, `FilasAceptadas`, `FilasRechazadas`) · `PatronFormula` = `^(?=[=+\-@\t\r])(?![+-][0-9][0-9.,]*$)` (`docs/reglas.md` §5; lo usan Preparar, Leer_y_validar y el paso 7b) | `PatronFormula` | |
| 4 | `On block error` (Name: `Corrida`) | Retry policy: None · Handle flow terminating errors: activado · al fallar: seguir al final del bloque y poner `EstadoCorrida` = `FALLO` | | ver «Errores» abajo |
| 4.1 | `Read text from file` | File path: `%RutaConfig%` · Store content as: List (each line is a list item) · Encoding: UTF-8 | `FileContents` → `LineasConfig` | sale del bloque: `FALLO` |
| 4.2 | `For each` (primera pasada) | sobre `LineasConfig`: solo la línea que `Starts with` `raiz_demo=`; su valor, sin espacios (`Get subtext` + `Trim text`), va a `RaizDemo` si está vacía. `raiz_demo` sale solo de `config.txt` | `RaizDemo` | |
| 4.3 | `If file exists` | `%RaizDemo%\control\config_escenario.txt` (ya con `RaizDemo` del 4.2) → `Read text from file` y se ponen sus líneas ANTES de las de `config.txt` (`Merge lists`) | `LineasConfig` | |
| 4.4 | `For each` | sobre `LineasConfig`: se salta la línea si `Starts with` `#` o no trae `=`; la clave es lo que va antes del PRIMER `=` y el valor todo lo demás (`Parse text` + `Get subtext`), porque `url_trm` lleva `=` dentro | clave y valor | |
| 4.5 | `If` + `Set variable` | por clave: `repo`→`Repo`, `fecha_corte`→`FechaCorte`, `url_trm`→`UrlTrm`, `reintentos_trm`→`ReintentosTrm`, `tolerancia_cop`→`TolCop`, `tolerancia_usd_pct`→`TolUsdPct`, `build_pad`→`BuildPad`. **Gana la primera vez que sale la clave**: antes de asignar, `If` la variable `Is empty` | | |
| 4.6 | `If file exists` | `%RaizDemo%\control\corrida.txt` → `Read text from file` (Store content as: Single text value) + `Trim text` | `IdCorrida` | |
| 4.7 | `Else` | `Convert datetime to text` de `Inicio` con formato `yyyyMMdd_HHmmss` y `Set variable` `IdCorrida` = `PAD_%texto%` | | |
| 4.8 | `Run subflow` | `Preparar` | | |
| 4.9 | `Run subflow` | `Leer_y_validar` | | |
| 4.10 | `If` | `ArchivosLeidos` > 0 → `Run subflow` `Conciliar` y `Run subflow` `Publicar`. Si es 0 (escenario `repetido`: todo es repetido o va a cuarentena), no se reescribe la conciliación, los rechazos ni el Excel, y `TrmOrigen` queda vacío | | |
| 5 | `End` (del `On block error`) | | | |
| 6 | `If` | `EstadoCorrida` = `FALLO` → `Get last error` (Clear error: activado) y `Set variable` `MensajeError` = `%LastError.Message%` (se cambian `;` y saltos de línea por espacio con `Replace text`) | `LastError` | |
| 7 | `Else if` | `Avisos` `Is not empty` → `EstadoCorrida` = `OK_CON_AVISOS` | | |
| 7b | `Replace text` | `TextoError` (el mensaje de 6 o los `Avisos` sin espacios a los lados) · regex `PatronFormula` por `'`: empieza con el primer aviso, que puede ser un nombre de archivo de `entrada\` como `=SUMA(1).csv` (`docs/reglas.md` §5) | `TextoError` | |
| 8 | `Get current date and time` | igual que 2 | `Fin` | |
| 9 | `Subtract dates` | From date: `Fin` · Subtract date: `Inicio` · Get difference in: Seconds | `TimeDifference` → `DuracionS` | |
| 10 | `Convert datetime to text` | `Inicio` y `Fin` con formato custom `dd\/MM\/yyyy HH\:mm\:ss` (la `\` hace que `/` y `:` salgan tal cual; en el texto Robin se escribe `\\/`) | | |
| 11 | `If file exists` (Doesn't exist) | `%RaizDemo%\control\bitacora.csv` → `Write text to file` con el encabezado de `docs/reglas.md` §4 | | |
| 12 | `Write text to file` | File path: `%RaizDemo%\control\bitacora.csv` · Text: la fila `id_corrida;inicio;fin;…;build_pad` · Append new line: activado · If file exists: Append content · Encoding: UTF-8 | | Si esto falla, la corrida no deja rastro: por eso va FUERA del `On block error` y es lo último |
| 13 | `Display message` | Título «Conciliación de recaudos», texto con el estado y la ruta del resumen HTML, cierre automático a los 5 segundos (`Display.ShowMessageDialog.ShowMessageWithTimeout`; parámetros sacados de la DLL de PAD, ver el catálogo) | | |

**Errores.** El `On block error` de Main atrapa cualquier error que se escape de los subflujos. Con «Handle flow terminating errors» activado también atrapa errores que normalmente detendrían el flujo. Al salir del bloque, la bitácora se escribe igual, con `FALLO` y el mensaje de `Get last error`.

---

## 2. Subflujo `Preparar`

Crea las carpetas que falten, lista los extractos y separa los repetidos por su huella.

| # | Acción | Parámetros | Produce | Si falla |
|---|---|---|---|---|
| 1 | `For each` sobre la lista `entrada, cartera, procesados, cuarentena, salida, trabajo, control` (`Create new list` + `Add item to list`) | | | |
| 1.1 | `If folder exists` (Doesn't exist) → `Create folder` | Create new folder into: `%RaizDemo%` · New folder name: el ítem | `NewFolder` | error al bloque de Main |
| 2 | `If file exists` (Doesn't exist) `control\procesados.csv` → `Write text to file` con `huella;archivo;id_corrida;fecha_proceso` | Encoding: UTF-8 | | |
| 2b | `Write text to file` | `salida\cuarentena_<fecha>.csv` con el encabezado `archivo;motivo` · If file exists: Overwrite content · Encoding: UTF-8. Cada corrida empieza su propia lista de cuarentena (los pasos 6.1 y 4.8 de Leer_y_validar anexan) | | |
| 3 | `Read text from file` | `control\procesados.csv` · Store content as: Single text value | `HuellasPrevias` (texto) | |
| 4 | `Get files in folder` | Folder: `%RaizDemo%\entrada` · File filter: `*.csv` · Include subfolders: desactivado · Sort by: Name · Descending: desactivado | `Files` → `Extractos` | error al bloque de Main |
| 5 | `Create new list` ×2 | | `ArchivosALeer`, `HuellasALeer` | |
| 6 | `For each` `Archivo` en `Extractos` | | | |
| 6.1 | `Replace text` + `Run PowerShell script` | Antes, cada `'` de la ruta se duplica (`RutaPs`): así un nombre de archivo con comilla no cierra el texto del script. Código: `(Get-FileHash -Algorithm SHA256 -LiteralPath '%RutaPs%').Hash` | `PowershellOutput`, `ScriptError` | Si `ScriptError` `Is not empty` (el archivo está bloqueado): se anota `archivo_bloqueado` en `cuarentena_<fecha>.csv` (el nombre pasa antes por `Replace text` con la regex `PatronFormula`, `docs/reglas.md` §5: `NombreCsv`) y en `Avisos`, `Increase variable` `ArchivosCuarentena`, el archivo se deja en `entrada\` y `Next loop` |
| 6.2 | `Trim text` | `PowershellOutput` | `Huella` | |
| 6.3 | `If` | `HuellasPrevias` Contains `%Huella%` **o** `HuellasALeer` Contains `%Huella%` → `Move file(s)` a `procesados\` con el nombre `<nombre>_repetido.csv` (primero `Rename file(s)` en `entrada\`, luego `Move file(s)` con If file exists: Overwrite) · se anota en `Avisos` (un repetido deja la corrida en `OK_CON_AVISOS`) · `Increase variable` `ArchivosRepetidos` · `Next loop` | | |
| 6.4 | `Add item to list` | `Archivo` a `ArchivosALeer` y `Huella` a `HuellasALeer`. La huella queda anotada aquí, antes de validar el archivo: un segundo archivo igual es repetido aunque el primero termine en cuarentena (`docs/reglas.md` §1) | | |

---

## 3. Subflujo `Leer_y_validar`

Detecta el banco, valida el archivo, valida cada fila y escribe `trabajo\movimientos.csv`. Reglas: `docs/reglas.md` §1 y §2. Formatos: `docs/formatos_bancos.md`.

| # | Acción | Parámetros | Produce | Si falla |
|---|---|---|---|---|
| 1 | `Write text to file` | `trabajo\movimientos.csv` con el encabezado `seq;banco;archivo;linea;fecha;fecha_texto;id_transaccion;referencia;moneda;monto;monto_texto;descripcion` · If file exists: Overwrite content · Encoding: UTF-8 | | |
| 2 | `Write text to file` | `trabajo\rechazos.csv` con `banco;archivo;linea;fecha;monto;moneda;referencia;motivo` (Overwrite). Va a `trabajo\` y no a `salida\`: si la corrida no lee ningún archivo, los rechazos de la corrida anterior se quedan como estaban | | |
| 3 | `Set variable` | `Seq` = 0 | | |
| 4 | `For each` `Archivo` en `ArchivosALeer` (con su índice para tomar la `Huella`) | | | |
| 4.1 | `If` / `Else if` | `Archivo.Name` `Starts with` `BANCO_UNO_` / `BANCO_DOS_` / `BANCO_TRES_` → `Set variable` `Banco`, `Separador`, `Encabezado`, `PatronFecha`, `FormatoFecha`. `Else` → motivo `banco_desconocido` (paso 4.8) | | |
| 4.2 | Solo Banco Tres: `Run PowerShell script` | Las dos rutas entran con la `'` duplicada (`RutaPs`, `DestinoPs`), como en Preparar 6.1. Si el archivo ya viene en UTF-8 (BOM, o tildes que son UTF-8 válido), sale con error; si no, lo pasa de Windows-1252 a UTF-8 en `trabajo\`: `$b=[IO.File]::ReadAllBytes('%Archivo.FullName%'); $u8=$false; if ($b.Length -ge 3 -and $b[0] -eq 0xEF -and $b[1] -eq 0xBB -and $b[2] -eq 0xBF) { $u8=$true } elseif ($b | Where-Object { $_ -gt 127 }) { try { [void](New-Object Text.UTF8Encoding $false, $true).GetString($b); $u8=$true } catch {} }; if ($u8) { throw 'UTF-8' }; $t=[Text.Encoding]::GetEncoding(1252).GetString($b); [IO.File]::WriteAllText('%RaizDemo%\trabajo\%Archivo.Name%',$t,(New-Object Text.UTF8Encoding $true))`. Desde ahí se lee la copia | `PowershellOutput`, `ScriptError` | `ScriptError` no vacío → `codificacion_invalida` |
| 4.3 | `Read text from file` | El archivo (o la copia) · Store content as: Single text value · Encoding: UTF-8 | `FileContents` → `Texto` | error de lectura → `archivo_bloqueado` |
| 4.4 | `If` | `Texto` Contains el carácter de reemplazo U+FFFD → `codificacion_invalida` | | |
| 4.5 | `Replace text` + `Split text` + `For each` | Se quitan los saltos de línea del final (`[\r\n]+$` por nada, regex) y `Texto` se parte con Custom delimiter `\r?\n` · Is regular expression: activado (un extracto puede llegar solo con LF). Una línea cuenta si, después de `Trim text`, `Is not empty`. No se usa `Is not blank`: en la corrida del 12-dic-2026 dejó pasar la línea vacía que queda después del último salto de línea, y cada archivo sumó una `fila_mal_formada` de más (554 filas leídas en vez de 539) | `TextList` → `Lineas` | |
| 4.6 | `If` | `Lineas.Count` < 2 → `archivo_vacio` | | |
| 4.7 | `If` | `Trim text` de `Lineas[0]` (y sin BOM: `Replace text` de U+FEFF por nada). En Banco Dos y Tres, si ese encabezado trae `;` → `encabezados_distintos` (después de cambiar su separador por `;` quedaría igual al esperado). Luego, `Not equal to` `Encabezado` → `encabezados_distintos` | | |
| 4.8 | (archivo malo) | `Replace text` del nombre con la regex `PatronFormula` por `'` (`docs/reglas.md` §5: un `=SUMA(1).csv` llega aquí con `banco_desconocido`) · `Write text to file` (Append) en `salida\cuarentena_<fecha>.csv` la fila `archivo;motivo` con ese nombre · `Move file(s)` a `cuarentena\` (If file exists: Overwrite), salvo si el motivo es `archivo_bloqueado`: ese se queda en `entrada\` · anota el motivo en `Avisos` · `Increase variable` `ArchivosCuarentena` · `Next loop` | | |
| 4.10 | `Increase variable` | `ArchivosLeidos` en 1 | | |
| 4.11 | `Loop` `Linea` de 1 a `Lineas.Count - 1` | cada línea de datos, ya sin las líneas en blanco | | |
| a | `Increase variable` | `FilasLeidas` | | |
| b | `Split text` + `If` | la línea se parte con el separador del banco (Custom delimiter, regular expression); si no quedan 7 columnas → motivo `fila_mal_formada` | `TextList` → `Fila` | |
| c | `Parse text` | Fecha con la regex del banco (Is regular expression: activado; First occurrence only: activado) | `Match` | sin coincidencia → `fecha_invalida` |
| d | `Convert text to datetime` | Date is represented in custom format: activado · Custom format: `dd\/MM\/yyyy`, `yyyy-MM-dd` o `dd-MM-yyyy` según el banco | `TextAsDateTime` | el `On error` de la acción (Continue flow run, Go to next action) marca `fecha_invalida`: así se rechaza el 31/02 |
| e | `Convert datetime to text` | `dd\/MM\/yyyy` | `FechaTexto` | |
| f | `Parse text` + `Replace text` | Monto según el banco (`docs/reglas.md` §2): Uno, si trae `.` debe cumplir `^\d{1,3}(\.\d{3})+(,\d{1,2})?$` (si no, `monto_invalido`) y luego se quitan los `.`; Dos, regla `^\d{1,3}(\.\d{3})+$`; Tres, nada. Use regular expressions for find and replace: activado | | |
| g | `Parse text` | `^\d+(,\d{1,2})?$` sobre el monto normalizado | `Match` | sin coincidencia → `monto_invalido` |
| h | `If` | el monto, sin la coma ni los ceros, queda vacío → `monto_cero` | | |
| i | `Change text case` (To upper case) + `Trim text` | moneda; si no es `COP` ni `USD` → `moneda_invalida` | | |
| j | `Replace text` (regex `\s` por nada) + `Change text case` | referencia; si no está vacía y no cumple `^FAC-\d{6}$` (`Parse text`) → `referencia_invalida` | | |
| k | (fila mala) | `Replace text` (regex `PatronFormula`, puesta en Main, paso 3: `^(?=[=+\-@\t\r])(?![+-][0-9][0-9.,]*$)` por `'`; `[0-9]` y no `\d`, que en .NET acepta cualquier dígito Unicode) sobre la fecha, el monto, la moneda y la referencia tal como venían: lo que empieza como una fórmula sale con `'` adelante, salvo un número con signo (`docs/reglas.md` §5) · `Write text to file` (Append) en `trabajo\rechazos.csv` con esos valores y el motivo · `Increase variable` `FilasRechazadas` · `Next loop` | `FechaRechazo`, `MontoRechazo`, `MonedaRechazo`, `RefRechazo` | |
| l | (fila buena) | `Pad text` para completar los decimales a 2 · `Increase variable` `Seq` · `Write text to file` (Append, UTF-8) la fila en `trabajo\movimientos.csv` · `Increase variable` `FilasAceptadas` | | |

Por qué Banco Tres pasa por PowerShell: `Read text from file` y `Read from CSV file` ofrecen System default, ASCII, Unicode, Unicode big-endian y UTF-8, pero no Windows-1252. «System default» depende de la configuración del PC, y el diseño prohíbe depender de ella. `Run PowerShell script` sí permite nombrar la página de códigos 1252.

---

## 4. Subflujo `Conciliar`

| # | Acción | Parámetros | Produce | Si falla |
|---|---|---|---|---|
| 1 | `Copy file(s)` | `%Repo%\sql\schema.ini` y `%RaizDemo%\cartera\cartera_abierta.csv` → `trabajo\` · If file exists: Overwrite | | error al bloque de Main |
| 2 | `Set variable` | `TrmOrigen` = `API`, `Intento` = 0 | | |
| 3 | `Loop condition` | mientras `Intento` < `ReintentosTrm` y `TrmOk` = falso | | |
| 3.1 | `Increase variable` | `Intento` | | |
| 3.2 | `Invoke web service` | URL: `%UrlTrm%` · Method: GET · Accept: `application/json` · Content type: `application/json` · Connection timeout: 30 · Fail on error status: activado · Save response: Get text into variable · Encoding: UTF-8 | `WebServiceResponse`, `StatusCode` | `On error` de la acción: Continue flow run · Go to next action. Si `StatusCode` no es 200 o hubo error, `Wait` unos segundos y otra vuelta |
| 3.3 | `Parse text` | `WebServiceResponse` con la regex `^\s*\[` (una lista JSON). Con `StatusCode` 200 y coincidencia, `TrmOk` = verdadero. **No se usa `Convert JSON to custom object`**: según la DLL de PAD (Newtonsoft.Json sin tocar `DateParseHandling`), vuelve DateTime las fechas ISO (`2026-11-26T00:00:00.000`) y, al usarlas como texto, PAD las escribe con la configuración regional (`26/11/2026 12:00:00 a. m.`); en la corrida del 12-dic-2026 `Convert text to datetime` no pudo leer ese texto y la corrida quedó `FALLO` | `PosLista` | sin coincidencia → otra vuelta |
| 4 | `Read text from file` + `Replace text` + `Split text` | `%Repo%\datos\trm_cache.csv` (UTF-8), sin los saltos del final y partido en líneas. Se lee siempre: sirve para el cuadre y, si la API no respondió después de los intentos, como fuente (`TrmOrigen` = `TRM de caché`, aviso en `Avisos`). Ya no pasa por `Read from CSV file` | `LineasCache` | |
| 5 | `Split text` + `For each` registro + `Parse text` | Con la API, la respuesta se parte en `}` (un pedazo por registro); con el caché, cada línea es un registro. De cada uno se sacan `vigenciadesde`, `vigenciahasta` y `valor` con regex: en el JSON por su nombre (`(?<="vigenciadesde"\s*:\s*")[0-9]{4}-[0-9]{2}-[0-9]{2}[^"]*`), en el caché por su lugar entre `;`. Un pedazo sin los tres (el `]` del final, el encabezado del caché) se salta. La fecha pasa a dd/mm/aaaa cortando el texto (`Parse text` del año, el mes y el día, y `Set variable`), sin `Convert text to datetime`; el valor va con coma decimal (`Replace text` `.` por `,`). `Write text to file` (Append) en `trabajo\trm.csv`: `desde;hasta;valor;valor_texto;origen` | | |
| 6 | Solo si la API respondió | `Write text to file` `salida\cuadre_trm_<fecha>.csv`: por cada fecha, valor de la API, valor del caché (la línea del caché que empieza por la misma `vigenciadesde` y `;`) y diferencia (debe ser 0). La diferencia sale comparando los dos valores como texto: iguales dan `0`, distintos `distinto` | | |
| 7 | `Read text from file` | `%Repo%\sql\conciliar.sql` · Single text value · UTF-8 | `SqlTexto` | |
| 8 | `Replace text` | Text to find: `--[^\r\n]*` · Replace with: vacío · Use regular expressions for find and replace: activado (Jet no acepta comentarios) | | |
| 9 | `Replace text` ×2 | `{TOL_COP}` por `%TolCop%` y `{TOL_USD_PCT}` por `%TolUsdPct%` | | |
| 10 | `Open SQL connection` | Connection string: `Provider=Microsoft.ACE.OLEDB.16.0;Data Source=%RaizDemo%\trabajo\;Extended Properties="text;HDR=Yes;FMT=Delimited"` (OLE DB, 64 bits) | `SQLConnection` | error al bloque de Main |
| 11 | `Execute SQL statement` | Get connection by: SQL connection variable · SQL statement: `%SqlTexto%` · Timeout: 30. El SQL ya saca `id_transaccion` y `descripcion` con el `'` de `docs/reglas.md` §5, así que el CSV y la hoja `Detalle` de Publicar no tienen que tocarlos | `QueryResult` (DataTable) → `Conciliacion` | |
| 11b | `Read text from file` + `Replace text` (los mismos pasos 7 y 8) + `Execute SQL statement` | `%Repo%\sql\sin_trm.sql` con la misma conexión · Timeout: 30 | `QueryResult` → `SinTrm` (DataTable con las columnas de `trabajo\rechazos.csv`) | |
| 11c | `For each` `Fila` en `SinTrm` | `Write text to file` (Append, UTF-8) en `trabajo\rechazos.csv` la fila `banco;archivo;linea;fecha;monto;moneda;referencia;motivo` · `Increase variable` `FilasRechazadas` · `Decrease variable` `FilasAceptadas`. Si hubo alguna, se anota en `Avisos` «Pagos en USD sin TRM vigente (sin_trm): N.» (así sale en el resumen de muestra). Se rechaza solo esa fila: la corrida sigue (`docs/reglas.md` §3). Sus valores ya vienen normalizados, así que no llevan el `'` del §5 | | |
| 12 | `Close SQL connection` | `SQLConnection` | | |
| 13 | `For each` `Fila` en `Conciliacion` | cuenta por estado con `If` + `Increase variable` (`Exactas`, `Parciales`, `Sobrepagos`, `SinReferencia`, `Duplicados`) | | |

La cadena de conexión y los dos SQL son los mismos que corre `herramientas/probar_sql.ps1` desde PowerShell de 64 bits con `System.Data.OleDb`. La referencia oficial dice que `Open SQL connection` solo acepta controladores de 64 bits.

`conciliar.sql` deja por fuera los pagos en USD sin TRM vigente y `sin_trm.sql` devuelve exactamente esos: entre los dos cubren cada fila de `trabajo\movimientos.csv` una sola vez. Antes de este cambio, una sola de esas filas hacía fallar la consulta y la corrida entera quedaba `FALLO`.

---

## 5. Subflujo `Publicar`

| # | Acción | Parámetros | Produce | Si falla |
|---|---|---|---|---|
| 1 | `Write to CSV file` | Variable to write to: `Conciliacion` · File path: `salida\conciliacion_<fecha>.csv` · Encoding: UTF-8 · Include column names: activado · If file exists: Overwrite · Separator: Semicolon | | error al bloque de Main |
| 1b | `Read text from file` + `Write text to file` | `trabajo\rechazos.csv` → `salida\rechazos_<fecha>.csv` (Overwrite). `Copy file(s)` no sirve: no cambia el nombre | | error al bloque de Main |
| 3 | `Launch Excel` | Launch Excel: and open the following document · Document path: `%Repo%\plantillas\plantilla_conciliacion.xlsx` · Make instance visible: desactivado · Open as read-only: activado (la plantilla no se toca: el paso 7 guarda con otro nombre) | `ExcelInstance` | `On error`: se anota en `Avisos` «Excel no abrió» y se sigue: el CSV ya quedó escrito |
| 4 | `Set active Excel worksheet` + `Write to Excel worksheet` | Hoja `Resumen`: Value to write: cada valor · Write mode: On specified cell · Column: B · Row: 5 a 20 (mapa abajo) | | |
| 5 | `Set variable` + `Find or replace in data table` | `ConciliacionExcel` = `Conciliacion`; en la columna `monto_original` se cambia `,` por `.` (solo para el Excel: el CSV del paso 1 ya quedó escrito con coma) | `ConciliacionExcel` | |
| 5b | `Set active Excel worksheet` + `Write to Excel worksheet` | Hoja `Detalle`: Value to write: `ConciliacionExcel` (la DataTable llena hacia la derecha y hacia abajo) · Column: A · Row: 2 | | |
| 6 | `Read from CSV file` + `Set active Excel worksheet` + `Write to Excel worksheet` | Hoja `Rechazos`: la tabla de `trabajo\rechazos.csv` desde A2 | | |
| 7 | `Close Excel` | Before closing Excel: Save document as · Document format: Excel Workbook (.xlsx) · Document path: `salida\conciliacion_<fecha>.xlsx` | | |
| 7b | `If` | Después de Excel, para que «Excel no abrió» también cuente: `Avisos` no vacío → estado del resumen `OK_CON_AVISOS` y sus avisos; si no, `OK` y «Sin avisos.» | `EstadoResumen`, `AvisosResumen` | |
| 8 | `Read text from file` | `%Repo%\plantillas\resumen.html` | `Html` | |
| 8b | `Replace text` ×3 por cada texto | `FechaCorte`, `IdCorrida`, `TrmOrigen`, el estado, `Avisos` y `BuildPad` se escapan para HTML: `&` por `&amp;`, luego `<` y `>`. `Avisos` lleva nombres de archivo, que vienen de afuera | | |
| 9 | `Replace text` ×20 | cada marcador `{{FECHA_CORTE}}`, `{{ID_CORRIDA}}`, `{{EXACTAS}}`, … por su variable (los textos, ya escapados) | | |
| 10 | `Write text to file` | `salida\resumen_<fecha>.html` · Overwrite · UTF-8 | | |
| 11 | `For each` archivo leído | `Move file(s)` a `procesados\` (If file exists: Overwrite) y `Write text to file` (Append) `huella;archivo;id_corrida;fecha_proceso` en `control\procesados.csv` | | |

**Mapa de la hoja Resumen (columna B).** 5 fecha de corte · 6 corrida · 7 inicio · 8 fin · 9 archivos leídos · 10 repetidos · 11 en cuarentena · 12 filas leídas · 13 aceptadas · 14 rechazadas · 15 EXACTA · 16 PARCIAL · 17 SOBREPAGO · 18 SIN_REFERENCIA · 19 DUPLICADO · 20 origen de la TRM.

La hoja `Detalle` tiene la columna de texto preformateada (`@`) para que Excel no cambie referencias ni fechas; los montos en pesos tienen formato de miles y `monto_original` (columna J) formato de miles con 2 decimales. Lo arma `herramientas/crear_plantilla.ps1`.

Por qué el paso 5: Excel solo vuelve número un texto como «1929.26» (con punto); «1929,26» lo deja como texto y entonces no le pone el punto de miles. Fuera de PAD, escribiendo por COM invisible, «1929.26» quedó como el número 1.929,26 y «1929,26» quedó como texto. Que `Write to Excel worksheet` haga lo mismo está **sin comprobar** (fase B); si deja la columna como texto, solo se pierde el punto de miles (el verificador compara los montos como números). Si en cambio la leyera con la configuración regional de Windows, donde el punto es de miles, «1929.26» quedaría 192.926, cien veces más: el verificador lo marcaría como diferencia en `monto_original`.

---

## Variables que pasan de un subflujo a otro

| Variable | La pone | La usan |
|---|---|---|
| `RaizDemo`, `Repo`, `FechaCorte`, `UrlTrm`, `ReintentosTrm`, `TolCop`, `TolUsdPct`, `BuildPad` | Main | todos |
| `PatronFormula` | Main | Preparar, Leer_y_validar, bitácora |
| `IdCorrida`, `Inicio` | Main | Publicar, bitácora |
| `ArchivosALeer`, `HuellasALeer` | Preparar | Leer_y_validar, Publicar |
| `ArchivosLeidos`, `ArchivosRepetidos`, `ArchivosCuarentena`, `FilasLeidas`, `FilasAceptadas`, `FilasRechazadas` | Preparar y Leer_y_validar | Publicar, bitácora |
| `TrmOrigen`, `Conciliacion`, `Exactas`, `Parciales`, `Sobrepagos`, `SinReferencia`, `Duplicados` | Conciliar | Publicar, bitácora |
| `Avisos`, `EstadoCorrida`, `MensajeError` | todos | Main |

## Cambios al escribir el texto

Al escribir `flujo/robin/` con las firmas reales de la build 11.2611.215.0 cambió esto frente a la primera versión de este diseño (las filas de arriba ya lo dicen):

- `config.txt` se parte en el primer `=`, no con `Split text`: `url_trm` trae `=` en la consulta.
- `Read from CSV file` no tiene «Get CSV fields as text» en esta build. Los extractos ya no pasan por esa acción: cada línea se parte con `Split text`, y así se aplica también la regla `fila_mal_formada`.
- `Display message` es `ShowMessageWithTimeout`, con los nombres de parámetro de la DLL.
- Los rechazos pasan a `salida\` con leer y escribir, no con `Copy file(s)`.
- La plantilla de Excel se abre en solo lectura y se guarda con otro nombre; ya no se copia antes.
- El cuadre de la TRM compara los valores como texto.
- Los repetidos también van a `Avisos`.
- Las rutas que entran a PowerShell duplican la comilla simple, y los textos del resumen HTML se escapan.
- Los textos de los extractos que empiezan como una fórmula salen con `'` adelante (`docs/reglas.md` §5): en la conciliación lo hace el SQL y en los rechazos, Leer_y_validar (paso k).
- Los nombres de archivo que salen en `cuarentena_<fecha>.csv` (Preparar 6.1, Leer_y_validar 4.8) y la columna `error` de la bitácora (Main 7b) pasan por la misma regla. `PatronFormula` se puso en Main porque la usan tres subflujos.

## Cambios tras la primera corrida real (12-dic-2026)

La corrida `limpio` del 12-dic-2026 (PAD 11.2611.215.0, Windows en español de Colombia) terminó en `FALLO` con 12 diferencias. El informe de diagnóstico de esa corrida no está en el repo; aquí queda lo que cambió en el texto:

- Leer_y_validar 4.5: las líneas en blanco se quitan con `Trim text` + `Is not empty`, después de borrar los saltos del final. Con `Is not blank` la línea vacía del final de cada extracto llegaba como fila: 15 archivos, 15 `fila_mal_formada` de más.
- Conciliar 3.3 a 6: la respuesta de la API se lee como texto con regex y las fechas se cortan del texto. `Convert text to datetime` (formato `yyyy-MM-ddTHH:mm:ss.fff`) fallaba en el primer registro, aunque la API manda `2026-11-26T00:00:00.000`, que ese formato lee. Lo más probable (deducido de la DLL de PAD, que usa Newtonsoft.Json sin tocar `DateParseHandling`): `Convert JSON to custom object` vuelve DateTime esas fechas y PAD las pasa a texto con la configuración regional. Prueba de que falló ahí: `trabajo\trm.csv` y `salida\cuadre_trm_<fecha>.csv` quedaron solo con el encabezado. El caché también se lee como texto.
- Main 10, Leer_y_validar d y e, Publicar (inicio, fin, fecha de corte y fecha de proceso) y `prueba_minima.txt`: los formatos de fecha escriben `\/` y `\:`. En español de Colombia los separadores ya son `/` y `:`, así que esto no causó la falla; evita que el flujo cambie en un PC con otra configuración (por ejemplo `.` como separador de fecha).

## Corrida real del 14-dic-2026

Con estos cambios el flujo corrió en PAD 11.2611.215.0 en los tres escenarios y `verificar.py` dio 0 diferencias en cada uno (cifras en el README). Se pegó con los subflujos llamados `Subflow_1` a `Subflow_4`, no con los nombres de `flujo/robin/` (detalle en el README, «Sin comprobar»).

## Cambios después de la corrida del 14-dic-2026

Salieron de una revisión del código. Se pegaron y corrieron el 22-dic-2026 en PAD 11.2612.152.0: 0 diferencias en los tres escenarios. Eso comprueba que PAD acepta el texto nuevo y que no dañó lo demás. No comprueba los casos nuevos, porque los datos de los tres escenarios no los tocan.

- Leer_y_validar 4.8: un archivo que queda `archivo_bloqueado` al leerlo (lo bloquearon entre Preparar y la lectura) ya no se intenta mover a `cuarentena\`; antes, el error de `Move file(s)` tumbaba la corrida.
- Leer_y_validar 4.7: un encabezado con `;` en Banco Dos o Tres va a `encabezados_distintos`, como en `verificar.py`. Y `verificar.py` compara el encabezado sin espacios en los extremos, como el `Trim text` del flujo.
- Publicar 7b: el estado y los avisos del resumen HTML se deciden después de intentar abrir Excel.

## Lo que falta comprobar en la fase B

La lista es de antes de la corrida del 14-dic-2026. Esa corrida (0 diferencias en los tres escenarios) cubre el pegado de los subflujos, que el SQL lea `movimientos.csv` y la TRM leída con regex (de la API y del caché). No cubre los formatos de fecha con `\/` y `\:`: el `Main` que corrió tenía el formato sin barras (ver README, «Sin comprobar»). La corrida del 22-dic-2026 cubre lo mismo con el texto de hoy. Sigue sin comprobar que `Handle flow terminating errors`, marcado a mano, atrape un error.

- Que PAD acepte el texto de `flujo/robin/` pegado (empezar por `prueba_minima.txt`, ver `GUIA_PEGAR.md`), y que el texto que devuelve al copiar sea el mismo.
- Que `trabajo\movimientos.csv` escrito por `Write text to file` (Encoding UTF-8) lo lea bien el SQL. Fuera de PAD se probó con UTF-8 con BOM, y en la corrida del 12-dic-2026 PAD lo escribió con BOM (`EF BB BF`); que el SQL lo lea dentro de PAD sigue **sin comprobar** (esa corrida falló antes del SQL).
- Que la respuesta de la TRM leída con regex y los formatos de fecha con `\/` y `\:` den dentro de PAD lo mismo que dan en .NET fuera de PAD (comprobado fuera de PAD con la respuesta real de la API y el caché).
- Que el `On block error` con «Handle flow terminating errors» atrape un error que sale de un subflujo.
- Que `Execute SQL statement` corra `sql/sin_trm.sql` (con `NOT EXISTS`) igual que fuera de PAD, y que la columna `monto_original` del Excel quede como número (paso 5 de Publicar).
- Que el `Replace text` con regex de Leer_y_validar (paso k) ponga el `'` como lo hace .NET fuera de PAD, y que `Write to Excel worksheet` lo deje como prefijo de texto. Por COM invisible, Excel guardó `'=1+1` como el texto `=1+1` con prefijo `'`, sin fórmula; `=1+1` sin apóstrofo quedó como fórmula en una celda con formato General.
