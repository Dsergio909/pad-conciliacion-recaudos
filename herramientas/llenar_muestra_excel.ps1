<#
.SYNOPSIS
  Llena una COPIA de la plantilla con una conciliación ya calculada, escribiendo celda por celda como texto,
  igual que «Write to Excel worksheet» de PAD. Sirve para revisar la plantilla con datos de verdad y para
  probar herramientas\leer_xlsx.ps1 y la comparación del Excel en verificar.py, sin PAD.
  No es la salida del flujo: el Excel real lo escribe el subflujo Publicar.
#>
param(
    [Parameter(Mandatory)] [string]$Conciliacion,
    [Parameter(Mandatory)] [string]$Rechazos,
    [Parameter(Mandatory)] [string]$Salida,
    [string]$Corrida = 'muestra-sin-pad'
)
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$det = Import-Csv -Path $Conciliacion -Delimiter ';' -Encoding UTF8
$rec = Import-Csv -Path $Rechazos -Delimiter ';' -Encoding UTF8
Copy-Item (Join-Path $repo 'plantillas\plantilla_conciliacion.xlsx') $Salida -Force

function Matriz($filas, [string[]]$conPunto = @()) {
    $cols = @($filas[0].PSObject.Properties.Name)
    $m = New-Object 'object[,]' $filas.Count, $cols.Count
    for ($i = 0; $i -lt $filas.Count; $i++) {
        for ($j = 0; $j -lt $cols.Count; $j++) {
            $t = [string]$filas[$i].($cols[$j])
            # Como el paso 5 de Publicar: monto_original con punto decimal, para que Excel lo vuelva número.
            if ($conPunto -contains $cols[$j]) { $t = $t.Replace(',', '.') }
            $m[$i, $j] = $t
        }
    }
    return , $m
}

$xl = New-Object -ComObject Excel.Application
$xl.Visible = $false; $xl.DisplayAlerts = $false
try {
    $wb = $xl.Workbooks.Open($Salida)
    $hd = $wb.Worksheets.Item('Detalle')
    $m = Matriz $det @('monto_original')
    $hd.Range($hd.Cells.Item(2, 1), $hd.Cells.Item(1 + $det.Count, 17)).Value2 = $m
    if ($rec.Count) {
        $hr = $wb.Worksheets.Item('Rechazos')
        $hr.Range($hr.Cells.Item(2, 1), $hr.Cells.Item(1 + $rec.Count, 8)).Value2 = (Matriz $rec)
    }
    $cuenta = { param($e) ($det | Where-Object { $_.estado -eq $e }).Count }
    $origen = ($det | Where-Object { $_.trm_origen } | Select-Object -First 1).trm_origen
    $valores = '04/12/2026', $Corrida, '', '', '', '', '', ($det.Count + $rec.Count), $det.Count, $rec.Count,
    (& $cuenta 'EXACTA'), (& $cuenta 'PARCIAL'), (& $cuenta 'SOBREPAGO'), (& $cuenta 'SIN_REFERENCIA'), (& $cuenta 'DUPLICADO'), $origen
    $hs = $wb.Worksheets.Item('Resumen')
    for ($i = 0; $i -lt $valores.Count; $i++) { $hs.Cells.Item(5 + $i, 2).Value2 = [string]$valores[$i] }
    $hs.Activate() | Out-Null
    $wb.Save(); $wb.Close($false)
} finally {
    $xl.Quit(); [void][Runtime.InteropServices.Marshal]::ReleaseComObject($xl); [GC]::Collect(); [GC]::WaitForPendingFinalizers()
}
Write-Output "MUESTRA: $(Split-Path $Salida -Leaf) con $($det.Count) filas de detalle y $($rec.Count) rechazos"
