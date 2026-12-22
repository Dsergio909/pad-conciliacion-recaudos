# Cómo pegar los subflujos en Power Automate

Los archivos de `flujo/robin/` son el texto de cada subflujo. Se copian del Bloc de notas y se pegan en Power Automate for desktop con Ctrl+V. Los botones van con su nombre en inglés, como salen en la interfaz.

## Antes de empezar

- Abre cada `.txt` con el Bloc de notas, Ctrl+A y Ctrl+C. No lo copies desde la vista de GitHub: puede cambiar los espacios.
- Si al pegar sale un error, no lo arregles a mano: copia el mensaje tal cual (o toma una captura) y guárdalo: dice qué hay que corregir en el `.txt`.
- Si PAD no acepta un texto al pegar, no muestra ningún error: simplemente no pega nada. Si la pestaña sigue vacía tras Ctrl+V, el texto tiene algo que PAD no entiende.
- No puedes pegar el flujo entero, con sus bloques `FUNCTION ... END FUNCTION`, en la pestaña Main: PAD lo ignora. Crea cada subflujo y pega su texto en su propia pestaña.
- Un nombre de acción mal escrito sí pega, pero queda como error en «Errors list» («Module ... or action ... wasn't found»).

## Paso 1. La prueba mínima (primero esto)

Sirve para saber si Power Automate acepta texto escrito fuera de él. Trae 10 acciones de módulo, más asignaciones, condiciones y comentarios, y no toca el repo: escriben y borran un archivo en la carpeta temporal de Windows.

1. Crea un flujo nuevo de prueba con **New flow** (por ejemplo `zz_sonda_formato`). Si ya existe, ábrelo y borra lo que tenga en `Main` (Ctrl+A y Supr en el lienzo).
2. Crea un subflujo vacío llamado exactamente `Sub_prueba`: **Subflows** > **New subflow**.
3. Vuelve a `Main`, haz clic en el lienzo y pega `prueba_minima.txt` con Ctrl+V.
4. Si pegó sin error, dale **Run**. Al final sale un mensaje. Lo esperado:
   - `Leído:` el texto con tildes, `50% listo`, `cuenta 3` y las comillas.
   - `Posición:` un número de 0 en adelante.
   - `FechaOk: False` (el 31/02 no existe).
   - `Bloque: atrapado`.
   - `Vacío: []`.
5. Haz clic en el lienzo de `Main`, Ctrl+A y Ctrl+C, pega eso en un archivo nuevo del Bloc de notas y guárdalo como `copiado_prueba.txt`. Con ese archivo se compara lo pegado contra lo que Power Automate guardó.

La prueba mínima se pegó y corrió el 12-dic-2026 con el resultado esperado, y la copia de vuelta fue idéntica (30 líneas, 0 diferencias). Después cambió una línea (la 17: el formato de fecha va como `dd\\/MM\\/yyyy`, ver `DISENO_ACCIONES.md`); esa versión no se ha pegado.

Si algo de esto falla, para aquí: lo que falle dice qué hay que corregir en los demás archivos.

## Paso 2. El flujo de conciliación

1. **New flow** con el nombre `PAD_Conciliacion_Recaudos`.
2. Crea los subflujos con estos nombres exactos, en este orden: `Preparar`, `Leer_y_validar`, `Conciliar`, `Publicar` (**Subflows** > **New subflow**). El flujo no usa variables de entrada ni de salida: no crees ninguna.
3. Pega cada archivo en su subflujo: `Main.txt` en `Main`, `Preparar.txt` en `Preparar`, y así con los demás.
4. En `Main`, abre la tercera acción (`Set variable` de `RutaConfig`) y cambia `{REPO}` por la carpeta donde está el repo. Debe quedar terminando en `\config.txt`.
5. En `Main`, abre la acción **On block error** llamada `Corrida` y marca **Handle flow terminating errors**. Este ajuste no se pudo escribir en el texto.
6. **Save**.
7. En `Main`, `Preparar`, `Leer_y_validar`, `Conciliar` y `Publicar`, haz Ctrl+A y Ctrl+C sobre el lienzo y guarda cada uno como `copiado_<subflujo>.txt`, para compararlo con el original.

## Paso 3. Correrlo

Desde la carpeta del repo, en PowerShell:

```
powershell -NoProfile -ExecutionPolicy Bypass -File .\lanzar.ps1 -Escenario limpio
```

Después con `-Escenario repetido` y con `-Escenario fallas`. El lanzador abre el flujo, espera la fila de la bitácora y corre el verificador. La última línea que imprime cada corrida (`VERIFICACION <escenario>: N diferencias`) dice el resultado; el detalle queda en `resultados\verificacion_<fecha>_<escenario>.md`.

Corre `lanzar.ps1` en una ventana de PowerShell abierta, no en segundo plano. El 22-dic-2026, lanzado en segundo plano, el flujo terminó bien pero `verificar.py` se quedó trabado. Si pasa, corre el verificador aparte; tarda unos 2 segundos:

```
py -3.12 verificar.py --config config.txt --escenario limpio --id-corrida <id de demo\control\corrida.txt>
```

## Paso 4. Comprobar que se pegó lo nuevo

Que una corrida dé 0 diferencias no prueba que se pegó el texto nuevo: si el pegado no entró, corre el viejo. Power Automate guarda lo que ejecutó en `%LOCALAPPDATA%\Microsoft\Power Automate Desktop\Console\Workspace\<flujo>\<id>\script.robin`. Compara ahí cada bloque `FUNCTION` con su archivo de `flujo/robin/`, sin contar las sangrías.
