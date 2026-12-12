<#
.SYNOPSIS
  Crea plantillas\plantilla_conciliacion.xlsx con el estilo «Libro auxiliar» (Excel por COM, invisible).

  Hojas:
    Resumen   títulos en A1:A3, sello «DATOS FICTICIOS» en E1, conceptos en A5:A20 y valores en B5:B20
              (el flujo escribe cada valor en su celda: ver flujo\DISENO_ACCIONES.md, subflujo Publicar).
    Detalle   encabezados en la fila 1 (los mismos nombres de columna de la conciliación); el flujo escribe
              la tabla desde A2.
    Rechazos  encabezados en la fila 1; el flujo escribe desde A2.

  Estilo: fondo blanco, tinta #262626, renglones alternos #f4f4f1, reglas de 1 px #c9c9c2, un solo acento
  violeta #4b2e83 (títulos, fila de encabezado y sello). Estados con texto y color: conciliado #2e7d32,
  diferencia #9a6700, rechazado #b3261e. Letra Segoe UI (está en Windows). Pesos sin decimales con punto de miles.
#>
param([string]$Destino = '')
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
if (-not $Destino) { $Destino = Join-Path $repo 'plantillas\plantilla_conciliacion.xlsx' }

function Color([string]$hex) {
    $r = [Convert]::ToInt32($hex.Substring(1, 2), 16); $g = [Convert]::ToInt32($hex.Substring(3, 2), 16); $b = [Convert]::ToInt32($hex.Substring(5, 2), 16)
    return $r + 256 * $g + 65536 * $b
}
$TINTA = Color '#262626'; $RENGLON = Color '#f4f4f1'; $REGLA = Color '#c9c9c2'; $VIOLETA = Color '#4b2e83'
$VERDE = Color '#2e7d32'; $AMBAR = Color '#9a6700'; $ROJO = Color '#b3261e'; $BLANCO = Color '#ffffff'
$FUENTE = 'Segoe UI'

$columnasDetalle = 'banco', 'archivo', 'linea', 'fecha', 'id_transaccion', 'referencia', 'descripcion', 'cliente', 'moneda',
'monto_original', 'trm', 'trm_origen', 'monto_cop', 'saldo_factura', 'pagado_factura', 'diferencia', 'estado'
$anchosDetalle = 11, 34, 6, 11, 13, 12, 28, 44, 7, 15, 10, 13, 14, 14, 14, 12, 16
$columnasRechazos = 'banco', 'archivo', 'linea', 'fecha', 'monto', 'moneda', 'referencia', 'motivo'
$anchosRechazos = 11, 34, 6, 12, 16, 8, 14, 22

function Letra([int]$n) { $s = ''; while ($n -gt 0) { $m = ($n - 1) % 26; $s = [char](65 + $m) + $s; $n = [int](($n - $m - 1) / 26) }; return $s }

function Encabezado($hoja, $columnas, $anchos) {
    for ($i = 0; $i -lt $columnas.Count; $i++) {
        $c = $hoja.Cells.Item(1, $i + 1)
        $c.Value2 = $columnas[$i]
        $hoja.Columns.Item($i + 1).ColumnWidth = $anchos[$i]
    }
    $ult = Letra $columnas.Count
    $cab = $hoja.Range("A1:${ult}1")
    $cab.Interior.Color = $VIOLETA; $cab.Font.Color = $BLANCO; $cab.Font.Bold = $true
    $cab.HorizontalAlignment = -4131  # izquierda
    $cuerpo = $hoja.Range("A2:${ult}1000")
    $cuerpo.NumberFormat = '@'
    $cuerpo.HorizontalAlignment = -4131
    # Renglones alternos y reglas finas fijas, como un libro auxiliar impreso. No se usan formatos
    # condicionales con fórmulas porque Excel por COM las pide en el idioma de la instalación.
    $hoja.Range("A1:${ult}1000").Borders.Item(12).LineStyle = 1
    $hoja.Range("A1:${ult}1000").Borders.Item(12).Color = $REGLA
    $hoja.Range("A1:${ult}1000").Borders.Item(9).LineStyle = 1
    $hoja.Range("A1:${ult}1000").Borders.Item(9).Color = $REGLA
    for ($f = 3; $f -le 1000; $f += 2) { $hoja.Range("A${f}:${ult}${f}").Interior.Color = $RENGLON }
    $hoja.Activate() | Out-Null
    $hoja.Application.ActiveWindow.SplitRow = 1
    $hoja.Application.ActiveWindow.FreezePanes = $true
    $hoja.Application.ActiveWindow.DisplayGridlines = $false
}

function Estado($rango, $texto, $color) {
    $f = $rango.FormatConditions.Add(1, 3, "=`"$texto`"")  # xlCellValue, xlEqual
    $f.Font.Color = $color; $f.Font.Bold = $true
}

$xl = New-Object -ComObject Excel.Application
$xl.Visible = $false
$xl.DisplayAlerts = $false
$xl.ScreenUpdating = $false
try {
    $wb = $xl.Workbooks.Add()
    while ($wb.Worksheets.Count -lt 3) { [void]$wb.Worksheets.Add([Type]::Missing, $wb.Worksheets.Item($wb.Worksheets.Count)) }
    $res = $wb.Worksheets.Item(1); $res.Name = 'Resumen'
    $det = $wb.Worksheets.Item(2); $det.Name = 'Detalle'
    $rec = $wb.Worksheets.Item(3); $rec.Name = 'Rechazos'
    foreach ($h in $res, $det, $rec) {
        $h.Cells.Font.Name = $FUENTE; $h.Cells.Font.Size = 10; $h.Cells.Font.Color = $TINTA
    }

    # ---- Detalle ----
    Encabezado $det $columnasDetalle $anchosDetalle
    foreach ($col in 'J', 'K') { $det.Range("${col}2:${col}1000").HorizontalAlignment = -4152 }   # derecha
    # Formato de miles en el idioma de esta instalación de Excel (NumberFormat en inglés salió mal en un Excel en español).
    $miles = $xl.International(4)
    $num = $det.Range('M2:P1000'); $num.NumberFormatLocal = "#$($miles)##0"; $num.HorizontalAlignment = -4152
    # monto_original (J) en su moneda: miles y 2 decimales. Excel solo lo vuelve número si llega con punto
    # decimal («1929.26»); por eso Publicar cambia la coma por punto en esa columna antes de escribirla.
    $det.Range('J2:J1000').NumberFormatLocal = "#$($miles)##0$($xl.International(3))00"
    $est = $det.Range('Q2:Q1000')
    Estado $est 'EXACTA' $VERDE
    foreach ($e in 'PARCIAL', 'SOBREPAGO', 'SIN_REFERENCIA', 'DUPLICADO') { Estado $est $e $AMBAR }
    $trmCache = $det.Range('L2:L1000').FormatConditions.Add(1, 3, '="TRM de caché"'); $trmCache.Font.Color = $AMBAR

    # ---- Rechazos ----
    Encabezado $rec $columnasRechazos $anchosRechazos
    $rec.Range('E2:E1000').HorizontalAlignment = -4152
    $mot = $rec.Range('H2:H1000'); $mot.Font.Color = $ROJO; $mot.Font.Bold = $true

    # ---- Resumen ----
    $res.Activate() | Out-Null
    $xl.ActiveWindow.DisplayGridlines = $false
    $res.Columns.Item(1).ColumnWidth = 34; $res.Columns.Item(2).ColumnWidth = 40
    $res.Columns.Item(3).ColumnWidth = 4; $res.Columns.Item(4).ColumnWidth = 4; $res.Columns.Item(5).ColumnWidth = 20
    $res.Range('A1').Value2 = 'Conciliación de recaudos'
    $res.Range('A1').Font.Size = 16; $res.Range('A1').Font.Bold = $true; $res.Range('A1').Font.Color = $VIOLETA
    $res.Range('A2').Value2 = 'Distribuidora Páramo Alto S.A.S. · empresa ficticia'
    $res.Range('A3').Value2 = 'Extractos de Banco Uno, Banco Dos y Banco Tres contra la cartera abierta'
    $sello = $res.Range('E1:E2'); $sello.Merge()
    $sello.Value2 = 'DATOS FICTICIOS'
    $sello.HorizontalAlignment = -4108; $sello.VerticalAlignment = -4108
    $sello.Font.Bold = $true; $sello.Font.Color = $VIOLETA
    foreach ($b in 7, 8, 9, 10) { $sello.Borders.Item($b).LineStyle = 1; $sello.Borders.Item($b).Weight = -4138; $sello.Borders.Item($b).Color = $VIOLETA }
    $conceptos = @(
        @('Concepto', 'Valor'),
        @('Fecha de corte', ''), @('Corrida', ''), @('Inicio', ''), @('Fin', ''),
        @('Archivos leídos', ''), @('Archivos repetidos (misma huella)', ''), @('Archivos en cuarentena', ''),
        @('Filas leídas', ''), @('Filas aceptadas', ''), @('Filas rechazadas', ''),
        @('EXACTA (conciliado)', ''), @('PARCIAL (diferencia)', ''), @('SOBREPAGO (diferencia)', ''),
        @('SIN_REFERENCIA (diferencia)', ''), @('DUPLICADO (diferencia)', ''), @('Origen de la TRM', '')
    )
    for ($i = 0; $i -lt $conceptos.Count; $i++) {
        $res.Cells.Item(4 + $i, 1).Value2 = $conceptos[$i][0]
        if ($conceptos[$i][1]) { $res.Cells.Item(4 + $i, 2).Value2 = $conceptos[$i][1] }
    }
    $res.Range('B5:B20').NumberFormat = '@'
    $res.Range('B5:B20').HorizontalAlignment = -4152
    $cab = $res.Range('A4:B4'); $cab.Interior.Color = $VIOLETA; $cab.Font.Color = $BLANCO; $cab.Font.Bold = $true
    for ($f = 5; $f -le 20; $f++) {
        $r = $res.Range("A${f}:B${f}")
        if ($f % 2 -eq 0) { $r.Interior.Color = $RENGLON }
        $r.Borders.Item(9).LineStyle = 1; $r.Borders.Item(9).Color = $REGLA
    }
    $res.Range('A15').Font.Color = $VERDE
    foreach ($f in 16, 17, 18, 19) { $res.Range("A$f").Font.Color = $AMBAR }
    $res.Range('A14').Font.Color = $ROJO
    $res.Range('A22').Value2 = 'Estados: EXACTA en verde = conciliado; PARCIAL, SOBREPAGO, SIN_REFERENCIA y DUPLICADO en ámbar = hay que revisar; rechazos en rojo.'
    $res.Range('A23').Value2 = 'TRM: Superintendencia Financiera de Colombia, datos.gov.co (conjunto 32sa-8pi3), CC BY-SA 4.0.'
    $res.Range('A22:A23').Font.Size = 9
    $res.Activate() | Out-Null

    if (Test-Path $Destino) { Remove-Item $Destino -Force }
    $wb.SaveAs($Destino, 51)  # xlOpenXMLWorkbook
    $wb.Close($false)
} finally {
    $xl.Quit()
    [void][Runtime.InteropServices.Marshal]::ReleaseComObject($xl)
    [GC]::Collect(); [GC]::WaitForPendingFinalizers()
}
& (Join-Path $PSScriptRoot 'limpiar_xlsx.ps1') -Archivo $Destino  # sin el nombre de la cuenta de Office ni la carpeta
Write-Output "PLANTILLA: $(Split-Path $Destino -Leaf) creada (Resumen, Detalle, Rechazos)"
