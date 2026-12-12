<#
.SYNOPSIS
  Lee cada hoja de un .xlsx con Excel por COM (invisible, solo lectura) y la deja en <Destino>\<hoja>.csv
  (UTF-8, separador «;»). Los números salen en formato invariante (punto decimal, sin miles) para que
  verificar.py los compare como números. Lo usa verificar.py cuando openpyxl no está instalado.
#>
param(
    [Parameter(Mandatory)] [string]$Archivo,
    [Parameter(Mandatory)] [string]$Destino
)
$ErrorActionPreference = 'Stop'
$inv = [Globalization.CultureInfo]::InvariantCulture
New-Item -ItemType Directory -Force -Path $Destino | Out-Null
$xl = New-Object -ComObject Excel.Application
$xl.Visible = $false
$xl.DisplayAlerts = $false
try {
    $wb = $xl.Workbooks.Open($Archivo, 0, $true)  # sin actualizar vínculos, solo lectura
    foreach ($ws in $wb.Worksheets) {
        $usado = $ws.UsedRange
        $filas = $usado.Rows.Count; $cols = $usado.Columns.Count
        $v = $usado.Value2
        $sb = New-Object System.Text.StringBuilder
        for ($f = 1; $f -le $filas; $f++) {
            $celdas = for ($c = 1; $c -le $cols; $c++) {
                $x = if ($filas -eq 1 -and $cols -eq 1) { $v } else { $v[$f, $c] }
                if ($null -eq $x) { '' }
                elseif ($x -is [double]) { if ($x -eq [math]::Floor($x)) { $x.ToString('0', $inv) } else { $x.ToString('R', $inv) } }
                else { ([string]$x).Replace(';', ',') }
            }
            $linea = $celdas -join ';'
            if ($linea.Trim(';') -ne '') { [void]$sb.AppendLine($linea) }
        }
        [IO.File]::WriteAllText((Join-Path $Destino ($ws.Name + '.csv')), $sb.ToString(), (New-Object System.Text.UTF8Encoding $true))
    }
    $wb.Close($false)
} finally {
    $xl.Quit()
    [void][Runtime.InteropServices.Marshal]::ReleaseComObject($xl)
    [GC]::Collect(); [GC]::WaitForPendingFinalizers()
}
