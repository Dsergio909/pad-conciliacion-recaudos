# Decisiones de diseño

## Por qué Power Automate for desktop y no la nube

Lo decidió el límite de la cuenta. Microsoft dejó de aceptar cuentas personales en Power Automate en la nube. En su página de cambios (learn.microsoft.com/en-us/power-platform/important-changes-coming, consultada el 12-dic-2026):

- «Starting May 27, 2025, support for personal Microsoft service accounts will be deprecated in Power Automate. This deprecation will end July 26, 2025.»
- «Users can't log into the Power Automate portal or mobile app with personal email accounts…»
- «Power Automate for desktop won't be affected and will continue to work with personal email accounts.»

Y en la guía para empezar con una cuenta personal (learn.microsoft.com/en-us/power-automate/desktop-flows/getting-started-msa): «Using Power Automate with a Microsoft account is available at no extra cost». Los flujos quedan guardados en el OneDrive de esa cuenta.

Por eso el proyecto es **Power Automate for desktop (RPA attended)**: corre en un PC, con alguien presente. No usa flujos de nube, Forms, Office Scripts, aprobaciones, Copilot, AI Builder ni conectores premium. Cómo sería en la nube está en `docs/equivalente_nube.md`, sin comprobar.

## Por qué la conciliación va en SQL

- Cruzar 500 movimientos contra 400 facturas con ciclos `For each` dentro del flujo es lento y difícil de revisar. Una consulta SQL se lee de una vez.
- La consulta vive en `sql/conciliar.sql` y el flujo la lee con `Read text from file`. Así la que corre PAD y la que se prueba fuera de PAD (`herramientas/probar_sql.ps1`) son el mismo archivo, con la misma cadena de conexión.
- El motor es el de Access sobre archivos de texto (proveedor `Microsoft.ACE.OLEDB.16.0`, 64 bits), que ya trae Office. No hay que instalar una base de datos.
- Jet SQL no tiene mediana ni funciones de ventana. Lo que no sale con SQL simple no se calcula en el flujo.
- Plan C, si un día el SQL no corre: la conciliación con `For each` sobre la DataTable y `Find or replace in data table`.

**Cambio frente al primer diseño.** La idea era un `schema.ini` en cada carpeta y una consulta que cruzara carpetas. En la prueba, el controlador de texto no aceptó tablas de otra carpeta en la misma consulta. Quedó así: el flujo copia la cartera a `trabajo\` y hay un solo `schema.ini`, en `trabajo\`.

## Por qué todo se lee como texto

Una cifra como `1.500` es mil quinientos en Colombia y uno coma cinco en Estados Unidos. Si el flujo dejara que Windows interprete montos y fechas, el resultado cambiaría según la configuración del PC. Por eso:

- Todo se lee como texto y se normaliza con acciones de texto (`Replace text`, `Parse text` con regex).
- Las fechas se convierten con un formato escrito en la acción (`Convert text to datetime` con formato propio), nunca con el formato del sistema.
- El `schema.ini` dice `TextDelimiter=none` para `movimientos.csv` y `trm.csv`. Esos dos los escribe el flujo sin comillas alrededor de nada, y si el motor de Access toma la comilla como delimitador, una sola sin cerrar se traga las filas de abajo: con la comilla en la fila 100 de la muestra quedaban 99 de 512, sin error. La cartera se deja como un CSV normal, porque viene de afuera: un cliente guardado como `"Uno; Dos"` es un solo campo, y sin delimitador se correrían las columnas (probado el 22-dic-2026 con el SQL, fuera de PAD). El costo es que una comilla suelta en la cartera puede dañar la consulta sin dar error. Para eso hay un freno simple: `lanzar.ps1` no abre el flujo y `verificar.py` falla si un renglón de la cartera tiene un número impar de comillas. Si el flujo se corre a mano desde Power Automate y no se verifica después, sí puede pasar: los subflujos no cambiaron.
- El `schema.ini` declara el separador, la coma decimal y el formato de fecha. Se probó en este PC con un archivo de punto decimal declarado con `DecimalSymbol=.` y lo leyó bien: manda el `schema.ini`, no Windows.
- Banco Tres llega en Windows-1252. Las acciones de lectura de PAD no traen esa codificación, así que un `Run PowerShell script` lo pasa a UTF-8 antes de leerlo.

## Por qué un oráculo aparte

`verificar.py` recalcula toda la conciliación en Python, sin SQL y sin PAD, desde los mismos archivos de entrada. Si el flujo y el oráculo dan lo mismo, fila por fila, es difícil que los dos estén mal de la misma forma. Además:

- El generador de datos (`datos/generar.py`) escribe su propia verdad (`esperado/`), y una prueba exige que el oráculo coincida con ella.
- Otra prueba siembra diferencias a propósito (un monto cambiado, una fila de más, una fila que falta, la bitácora mal) y exige que `verificar.py` las encuentre. Así se sabe que el verificador no aprueba todo.

## Otras decisiones

| Decisión | Por qué |
|---|---|
| Sin variables de entrada ni de salida en el flujo | No está confirmado que el texto copiado las traiga, y con entradas la consola las pide en pantalla |
| El id de la corrida entra por `control\corrida.txt` | Lo escribe `lanzar.ps1`; así la bitácora se cruza con la corrida que se lanzó |
| La configuración del escenario `fallas` entra por `control\config_escenario.txt` | Cambia solo la URL de la TRM (a un host que no existe) sin tocar `config.txt` ni la red del PC |
| Un archivo bloqueado se queda en `entrada\` | Un archivo bloqueado no se puede mover. Queda anotado en cuarentena y en la bitácora, y entra en la próxima corrida |
| El reenvío se llama `BANCO_UNO_FICTICIO_20261201reenvio.csv` | Al ordenar por nombre queda después del original, así siempre se procesa primero el original |
| Sin correo al final | El aviso es el resumen HTML. Las acciones de Outlook atarían la demo a una cuenta |
| El diálogo de confirmación de la URL `ms-powerautomate:` se deja encendido | Microsoft dice que apagarlo es un riesgo de seguridad |
| No se crea ninguna tarea programada | Se documenta la forma oficial, pero lanzar el flujo es decisión de quien lo usa |
| Empresa ficticia «Distribuidora Páramo Alto S.A.S.» | El nombre del primer diseño se parecía a empresas reales de Colombia |
