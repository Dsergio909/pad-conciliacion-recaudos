# El mismo proceso como flujo de nube

> **Diseño sin comprobar: Power Automate en la nube dejó de aceptar cuentas personales el 26-jul-2025** (learn.microsoft.com/en-us/power-platform/important-changes-coming, consultado el 14-dic-2026). Que entonces exija una cuenta de trabajo o de estudio no lo dice la página con esas palabras: sin comprobar. Nada de esta página se construyó ni se corrió. Es para mostrar cómo se llevaría el proceso a la nube si hubiera una cuenta de trabajo.

> **Diseño sin comprobar.** Los nombres de los pasos son los de Power Automate en la nube según su documentación; no se abrieron en el diseñador.

## Forma general

| Paso | Acción en la nube | Qué hace |
|---|---|---|
| 1 | Disparador `Recurrence` | Todos los días hábiles a las 7:00 a. m., hora de Bogotá |
| 2 | `Initialize variable` | id de corrida, contadores y estado |
| 3 | `Scope` «Try» | Todo el proceso va adentro |
| 3.1 | Listar los extractos de la carpeta de entrada (SharePoint o OneDrive para el trabajo) | Reemplaza `Get files in folder` |
| 3.2 | `Apply to each` extracto | Leer, validar y separar repetidos por su huella |
| 3.3 | `HTTP` (conector premium) o el conector que permita la licencia contra la API de la TRM, con su política de reintentos | Reemplaza `Invoke web service` |
| 3.4 | Conciliar | En la nube no hay controlador de texto de Access: el cruce iría a Dataverse, a un SQL en la nube o a un script de Excel (Office Scripts). Ninguno se probó |
| 3.5 | Escribir el Excel y el resumen | Conector de Excel Online (Business) |
| 4 | `Scope` «Catch» con `Configure run after` = has failed, has timed out | Escribe la fila de la bitácora con estado `FALLO` y el error |
| 4.1 | `Terminate` con estado `Failed` | Deja la corrida marcada como fallida en el historial |
| 5 | `Scope` «Finally» con `Configure run after` = is successful, has failed, is skipped, has timed out | Escribe la bitácora de la corrida buena |

## Límites que habría que respetar (perfil Low)

Según la página de límites de Power Automate (learn.microsoft.com/en-us/power-automate/limits-and-config, consultada el 12-dic-2026), el perfil Low es el de las licencias gratuitas, de Microsoft 365 y de prueba:

- «Apply to each array item»: 5,000 para Low. El caso ficticio trae 539 filas en toda la semana (`esperado/resumen_esperado.json`), así que cabe; un volumen diez veces mayor ya no cabría en un solo ciclo.
- «Apply to each concurrency»: 1 por defecto, se puede subir hasta 50. Con contadores en variables hay que dejarlo en 1, porque varias vueltas a la vez se pisan los contadores.
- «Run duration»: 30 días.

## Lo que se pierde frente a la versión de escritorio

- El SQL probado fuera del flujo: en la nube habría que reescribir la conciliación.
- La lectura de archivos locales: los extractos tendrían que llegar a SharePoint o a OneDrive para el trabajo.

## Lo que se gana

- Se dispara solo, sin un PC encendido ni alguien presente.
- Historial central de corridas, aprobaciones y avisos por correo o Teams.
