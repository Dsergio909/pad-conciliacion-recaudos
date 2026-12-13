# Catálogo de acciones de los subflujos

Firmas de cada acción que usan los archivos de `flujo/robin/`, para Power Automate para escritorio 11.2611.215.0 (Microsoft Store, 12-dic-2026). `herramientas/validar_robin.py` lee la primera tabla: una acción o un parámetro que no esté aquí es un error.

## De dónde salen

1. **Sonda**: acciones puestas a mano en un flujo de prueba, copiadas con Ctrl+A y Ctrl+C. Es la fuente más fuerte: es el texto que PAD mismo escribe.
2. **DLL**: los ensamblados .NET de la instalación de PAD, leídos solo por reflexión (sin ejecutar PAD ni copiar nada). De cada acción se leen su identificador (`ActionAttribute` o `ConditionActionAttribute`), sus parámetros (`InputArgumentAttribute` con orden, obligatorio y valor por defecto; `OutputArgumentAttribute` con el nombre de la variable que crea) y sus variantes (los selectores `ActionSelector`, cuyo constructor dice qué parámetros quedan fijos u ocultos). Prueba del método: reproduce exactas las 4 acciones y la asignación (`SET`) que trae la sonda, con sus parámetros en el mismo orden.
3. **Impresor Robin.Language**: los métodos que convierten el programa en texto, dentro de `Microsoft.Flow.RPA.Desktop.Robin.Language.dll`. De ahí salen las sentencias (IF, LOOP, CALL, comentarios) y cómo se escribe un texto.

Estado: **comprobado** si lo dice la sonda o la DLL; **sin comprobar** si se dedujo. Que la firma esté comprobada no prueba que PAD acepte el texto pegado: eso lo dice `prueba_minima.txt` (ver `GUIA_PEGAR.md`).

## Cómo leer la tabla

- Entradas en el orden en que PAD las escribe. Entre corchetes, las opcionales o con valor por defecto: se pueden omitir.
- Entre paréntesis, los valores de una lista: se escriben `Módulo.Lista.Valor` (ejemplo: `File.IfFileExists.Append`).
- Salidas: `Parámetro=> variable que PAD propone`. En el texto se puede poner otro nombre de variable.

## Acciones

| Acción | Entradas | Salidas | Usada en | Fuente | Estado |
|---|---|---|---|---|---|
| `Database.Close` | Connection | (ninguna) | Conciliar.txt | DLL | comprobado (DLL) |
| `Database.Connect.Connect` | ConnectionString | Connection=> SQLConnection | Conciliar.txt | sonda + DLL | comprobado (sonda) |
| `Database.ExecuteSqlStatement.Execute` | Connection, Statement, [Timeout] | Result=> QueryResult | Conciliar.txt | sonda + DLL | comprobado (sonda) |
| `DateTime.GetCurrentDateTime.Local` | [DateTimeFormat] (DateTime.DateTimeFormat.DateAndTime/DateOnly) | CurrentDateTime=> CurrentDateTime | Main.txt, Publicar.txt | sonda + DLL | comprobado (sonda) |
| `DateTime.Subtract` | FromDate, SubstractDate, [TimeUnit] (DateTime.DifferenceTimeUnit.Seconds/Minutes/Hours/Days) | TimeDifference=> TimeDifference | Main.txt | DLL | comprobado (DLL) |
| `Display.ShowMessageDialog.ShowMessage` | [Title], [Message], [Icon] (Display.Icon.None/Information/Question/Warning/ErrorIcon), [Buttons] (Display.Buttons.OK/OKCancel/YesNo/YesNoCancel/AbortRetryIgnore/RetryCancel), [DefaultButton] (Display.DefaultButton.Button1/Button2/Button3), [IsTopMost] | ButtonPressed=> ButtonPressed | Main.txt, prueba_minima.txt | sonda + DLL | comprobado (sonda) |
| `Display.ShowMessageDialog.ShowMessageWithTimeout` | [Title], [Message], [Icon] (Display.Icon.None/Information/Question/Warning/ErrorIcon), [Buttons] (Display.Buttons.OK/OKCancel/YesNo/YesNoCancel/AbortRetryIgnore/RetryCancel), [DefaultButton] (Display.DefaultButton.Button1/Button2/Button3), [IsTopMost], [Timeout] | ButtonPressed=> ButtonPressed | Main.txt | DLL | comprobado (DLL) |
| `Excel.CloseExcel.CloseAndSaveAs` | Instance, [DocumentFormat] (Excel.ExcelFormat.FromExtension/OpenXmlWorkbook/OpenXmlWorkbookMacroEnabled/Excel8/WebPage/Template/TemplateMacroEnabled/Template8/Text/UnicodeText/TextMacintosh/TextDOS/…), [XmlMapName], DocumentPath | (ninguna) | Publicar.txt | DLL | comprobado (DLL) |
| `Excel.LaunchExcel.LaunchAndOpen` | Path, [Visible], [ReadProtectionPassword], [WriteProtectionPassword], [ReadOnly], [LoadAddInsAndMacros], [UseMachineLocale] | Instance=> ExcelInstance | Publicar.txt | DLL | comprobado (DLL) |
| `Excel.SetActiveWorksheet.ActivateWorksheetByName` | Instance, Name | (ninguna) | Publicar.txt | DLL | comprobado (DLL) |
| `Excel.WriteToExcel.WriteCell` | Instance, Value, Column, Row | (ninguna) | Publicar.txt | DLL | comprobado (DLL) |
| `File.Copy` | Files, Destination, [IfFileExists] (File.IfExists.DoNothing/Overwrite) | CopiedFiles=> CopiedFiles | Conciliar.txt | DLL | comprobado (DLL) |
| `File.Delete` | Files | (ninguna) | prueba_minima.txt | DLL | comprobado (DLL) |
| `File.IfFile.DoesNotExist` | File | (ninguna) | Main.txt, Preparar.txt | DLL | comprobado (DLL) |
| `File.IfFile.Exists` | File | (ninguna) | Main.txt, prueba_minima.txt | DLL | comprobado (DLL) |
| `File.Move` | Files, Destination, [IfFileExists] (File.IfExists.DoNothing/Overwrite) | MovedFiles=> MovedFiles | Leer_y_validar.txt, Preparar.txt, Publicar.txt | DLL | comprobado (DLL) |
| `File.ReadFromCSVFile.ReadCSV` | CSVFile, [Encoding] (File.CSVEncoding.UTF8/Unicode/BigEndianUnicode/UTF8NoBOM/UnicodeNoBOM/SystemDefault/ASCII), [TrimFields], [FirstLineContainsColumnNames], [ColumnsSeparator] (File.CSVColumnsSeparator.SystemDefault/Comma/Semicolon/Tab) | CSVTable=> CSVTable | Publicar.txt | DLL; prefijo de la lista deducido | sin comprobar (prefijo `File.CSVColumnsSeparator`) |
| `File.ReadTextFromFile.ReadText` | File, [Encoding] (File.TextFileEncoding.DefaultEncoding/ANSI/Unicode/BigEndianUnicode/UTF8) | Content=> FileContents | Conciliar.txt, Leer_y_validar.txt, Main.txt, Preparar.txt, Publicar.txt, prueba_minima.txt | DLL | comprobado (DLL) |
| `File.ReadTextFromFile.ReadTextAsList` | File, [Encoding] (File.TextFileEncoding.DefaultEncoding/ANSI/Unicode/BigEndianUnicode/UTF8) | Contents=> FileContents | Main.txt | DLL | comprobado (DLL) |
| `File.RenameFiles.Rename` | Files, NewName, [KeepExtension], [IfFileExists] (File.IfExists.DoNothing/Overwrite) | RenamedFiles=> RenamedFiles | Preparar.txt | DLL | comprobado (DLL) |
| `File.WriteText` | File, [TextToWrite], [AppendNewLine], [IfFileExists] (File.IfFileExists.Overwrite/Append), [Encoding] (File.FileEncoding.DefaultEncoding/ANSI/Unicode/BigEndianUnicode/UTF8/UnicodeNoBOM/UTF8NoBOM) | (ninguna) | Conciliar.txt, Leer_y_validar.txt, Main.txt, Preparar.txt, Publicar.txt, prueba_minima.txt | DLL | comprobado (DLL) |
| `File.WriteToCSVFile.WriteCSV` | VariableToWrite, CSVFile, [CsvFileEncoding] (File.CSVEncoding.UTF8/Unicode/BigEndianUnicode/UTF8NoBOM/UnicodeNoBOM/SystemDefault/ASCII), [IncludeColumnNames], [IfFileExists] (File.IfFileExists.Overwrite/Append), [ColumnsSeparator] (File.CSVColumnsSeparator.SystemDefault/Comma/Semicolon/Tab) | (ninguna) | Publicar.txt | DLL; prefijo de la lista deducido | sin comprobar (prefijo `File.CSVColumnsSeparator`) |
| `Folder.Create` | FolderPath, FolderName | Folder=> NewFolder | Preparar.txt | DLL | comprobado (DLL) |
| `Folder.GetFiles` | Folder, [FileFilter], [IncludeSubfolders], [FailOnAccessDenied], [SortBy1] (Folder.SortBy.NoSort/FullName/RootPath/Directory/Name/NameWithoutExtension/Extension/Size/CreationTime/LastAccessed/LastModified/IsHidden/…), [SortDescending1], [SortBy2] (Folder.SortBy.NoSort/FullName/RootPath/Directory/Name/NameWithoutExtension/Extension/Size/CreationTime/LastAccessed/LastModified/IsHidden/…), [SortDescending2], [SortBy3] (Folder.SortBy.NoSort/FullName/RootPath/Directory/Name/NameWithoutExtension/Extension/Size/CreationTime/LastAccessed/LastModified/IsHidden/…), [SortDescending3] | Files=> Files | Preparar.txt | DLL | comprobado (DLL) |
| `Folder.IfFolderExists.DoesNotExist` | Path | (ninguna) | Preparar.txt | DLL | comprobado (DLL) |
| `Scripting.RunPowershellScript.RunScript` | [Script] | ScriptError=> ScriptError, ScriptOutput=> PowershellOutput | Leer_y_validar.txt, Preparar.txt | pegado en PAD | comprobado (nombre pegado en PAD el 12-dic-2026; la comprobación anterior «por DLL», con el módulo `System`, estaba mal); la salida `ScriptError`, sin comprobar dentro de PAD |
| `System.GetEnvironmentVariable.GetEnvironmentVariable` | Name | Value=> EnvironmentVariableValue | prueba_minima.txt | DLL | comprobado (DLL) |
| `Text.ChangeCase` | [Text], [NewCase] (Text.CaseOption.UpperCase/LowerCase/TitleCase/SentenceCase) | Result=> TextWithNewCase | Leer_y_validar.txt | DLL | comprobado (DLL) |
| `Text.ConvertDateTimeToText.FromCustomDateTime` | DateTime, CustomFormat | Result=> FormattedDateTime | Leer_y_validar.txt, Main.txt, Publicar.txt | DLL | comprobado (DLL) |
| `Text.ConvertTextToDateTime.ToDateTimeCustomFormat` | Text, CustomFormat | DateTime=> TextAsDateTime | Leer_y_validar.txt, Publicar.txt, prueba_minima.txt | DLL | comprobado (DLL) |
| `Text.GetSubtext.GetSubtextFrom` | Text, CharacterPosition | Subtext=> Subtext | Leer_y_validar.txt, Main.txt | DLL | comprobado (DLL) |
| `Text.GetSubtext.GetSubtextFromStartTo` | Text, NumberOfChars | Subtext=> Subtext | Leer_y_validar.txt, Main.txt | DLL | comprobado (DLL) |
| `Text.Pad` | [Text], [PadPosition] (Text.PadPosition.Left/Right), [PaddingText], [TotalLength] | PaddedText=> PaddedText | Leer_y_validar.txt | DLL | comprobado (DLL) |
| `Text.ParseText.ParseForFirstOccurrence` | Text, TextToFind, [StartingPosition], [IgnoreCase] | OccurrencePosition=> Position | Leer_y_validar.txt, Main.txt | DLL | comprobado (DLL) |
| `Text.ParseText.RegexParseForFirstOccurrence` | Text, TextToFind, [StartingPosition], [IgnoreCase] | Match=> Match, OccurrencePosition=> Position | Conciliar.txt, Leer_y_validar.txt, prueba_minima.txt | DLL | comprobado (DLL) |
| `Text.Replace.ReplaceText` | Text, TextToFind, [IgnoreCase], ReplaceWith, [ActivateEscapeSequences], [ComparisonType] (Text.TextComparisonType.CultureSensitive/Ordinal) | Result=> Replaced | Conciliar.txt, Leer_y_validar.txt, Preparar.txt, Publicar.txt | DLL | comprobado (DLL) |
| `Text.Replace.ReplaceTextWithRegex` | Text, TextToFind, [IgnoreCase], ReplaceWith, [ActivateEscapeSequences] | Result=> Replaced | Conciliar.txt, Leer_y_validar.txt, Main.txt | DLL | comprobado (DLL) |
| `Text.SplitText.SplitWithDelimiter` | Text, CustomDelimiter, [IsRegEx] | Result=> TextList | Conciliar.txt, Leer_y_validar.txt | DLL | comprobado (DLL) |
| `Text.ToNumber` | Text | Number=> TextAsNumber | Conciliar.txt | DLL | comprobado (DLL) |
| `Text.Trim` | [Text], [TrimOption] (Text.TrimOption.FromStart/ToEnd/Both) | TrimmedText=> TrimmedText | Leer_y_validar.txt, Main.txt, Preparar.txt, Publicar.txt | DLL | comprobado (DLL) |
| `Variables.AddItemToList` | Item, List | (ninguna) | Leer_y_validar.txt, Preparar.txt | DLL | comprobado (DLL) |
| `Variables.ConvertJsonToCustomObject` | Json | CustomObject=> JsonAsCustomObject | ninguno: `validar_robin.py` la prohíbe | DLL | comprobado (DLL); no se usa: vuelve DateTime las fechas ISO del JSON y PAD las pasa a texto con la configuración regional (corrida del 12-dic-2026) |
| `Variables.CreateNewList` | (ninguna) | List=> List | Leer_y_validar.txt, Preparar.txt | DLL | comprobado (DLL) |
| `Variables.DecreaseVariable` | Value, DecrementValue | (ninguna) | Conciliar.txt | DLL | comprobado (DLL) |
| `Variables.FindOrReplaceInDataTable.ReplaceItemInDataTableByColumnIndex` | DataTable, [AllMatches], ValueToFind, [MatchCase], [MatchEntireCellContents], TextToReplaceWith, ColumnNameOrIndex | DataTableMatches=> DataTableMatches | Publicar.txt | DLL | comprobado (DLL) |
| `Variables.IncreaseVariable` | Value, IncrementValue | (ninguna) | Conciliar.txt, Leer_y_validar.txt, Preparar.txt, prueba_minima.txt | DLL | comprobado (DLL) |
| `Variables.MergeLists` | FirstList, SecondList | OutputList=> OutputList | Main.txt | DLL | comprobado (DLL) |
| `Web.InvokeWebService.InvokeWebService` | Url, [Method] (Web.Method.Get/Post/Connect/Head/Put/Delete/Options/Trace/Patch), [Accept], [ContentType], [CustomHeaders], [RequestBody], [ConnectionTimeout], [FollowRedirection], [ClearCookies], [FailOnErrorStatus], [EncodeRequestBody], [UserAgent], [Encoding] (Web.Encoding.AutoDetect/IBM037/IBM437/IBM500/ASMO_708/DOS_720/ibm737/ibm775/ibm850/ibm852/IBM855/ibm857/…), [AcceptUntrustedCertificates], [TrimRequestBody] | Response=> WebServiceResponse, ResponseHeaders=> WebServiceResponseHeaders, StatusCode=> StatusCode | Conciliar.txt | DLL | comprobado (DLL) |

## Sentencias del lenguaje

| Sentencia | Forma | Fuente | Estado |
|---|---|---|---|
| Asignar | `SET Var TO valor` | sonda | comprobado |
| Condición | `IF (a) = (b) THEN` … `ELSE IF … THEN` … `ELSE` … `END` | sonda (IF), impresor (ELSE) | comprobado |
| Condición con acción | `IF (File.IfFile.Exists File: x) THEN` | impresor | comprobado |
| Funciones en condiciones | `StartsWith(texto, buscado, IgnorarMayúsculas)`, `Contains(...)`, `IsEmpty(x)`, `IsNotEmpty(x)` | impresor y Robin.Core | comprobado; `IsEmpty` y `IsNotEmpty` con el texto vacío, también en la corrida del 12-dic-2026 |
| Funciones que no se usan | `IsBlank(x)`, `IsNotBlank(x)`: PAD las acepta, pero en la corrida del 12-dic-2026 `IsNotBlank` dejó pasar la línea vacía del final de cada extracto. `validar_robin.py` las rechaza | corrida real | prohibidas |
| Operadores | `= <> < <= > >=` | impresor | comprobado |
| Recorrer lista | `LOOP FOREACH x IN lista` … `END` | sonda | comprobado |
| Bucle con contador | `LOOP i FROM a TO b STEP c` … `END` | impresor | comprobado |
| Bucle mientras | `LOOP WHILE (a) = (b)` … `END` | impresor | comprobado |
| Salir o saltar | `EXIT LOOP`, `NEXT LOOP` | impresor | comprobado |
| Llamar subflujo | `CALL Nombre` | impresor | comprobado |
| Esperar | `WAIT 5` | impresor | comprobado |
| Terminar el flujo | `EXIT Code: 1 ErrorMessage: texto` | impresor | comprobado |
| Comentario | `# texto` | impresor | comprobado |
| Error de una acción | `ON ERROR` / (vacío o sentencias a 4 espacios) / `END`, en la columna 0, justo debajo de la acción | sonda (vacío) | comprobado vacío; con sentencias adentro, sin comprobar |
| Bloque de errores | `BLOCK Nombre` / `ON BLOCK ERROR` … `END` / acciones / `END` | sonda (vacío) | comprobado vacío; con nombre y sentencias, sin comprobar |
| «Handle flow terminating errors» del bloque | no se encontró cómo se escribe | ninguna | sin comprobar: se marca a mano (`GUIA_PEGAR.md`) |
| Último error | `ERROR => LastError Reset: True` | impresor y Robin.Core | comprobado |
| Texto | `$'''texto'''`; `\\` es una barra invertida, `\'` un apóstrofo, `\"` una comilla, `%%` un signo de porcentaje | impresor | comprobado en la DLL; el pegado, sin comprobar |
| Texto vacío | `$''''''`, o dos acentos graves como valor de un parámetro | sonda (acentos) | acentos comprobado; `$''''''` sin comprobar |
| Expresión dentro de un texto | `$'''%RaizDemo%\\salida'''`, `%Cuenta + 1%`, `%Fila[0]%`, `%Registro['valor']%` | impresor | comprobado en la DLL; el pegado, sin comprobar |
| Variable sola como valor | `File: RutaConfig` (sin %) | sonda | comprobado |
| Expresión como valor | `CharacterPosition: PosComa + 1` | impresor | sin comprobar |

Reglas que usa este proyecto aunque PAD no las exija:

- Dos expresiones nunca van pegadas (`%a%%b%` se lee como un % literal): siempre hay un carácter entre ellas.
- Ninguna ruta fija: todas salen de `config.txt` (`RaizDemo`, `Repo`).
- En un formato de fecha propio (`CustomFormat`), `/` y `:` van con barra invertida (`$'''dd\\/MM\\/yyyy HH\\:mm\\:ss'''`): sin ella, .NET pone el separador de la configuración regional. `validar_robin.py` lo revisa, también en las variables que llegan como formato (`FormatoFecha`).
