# crear_antes.ps1: arma la imagen «antes» del README: el cruce manual que hace hoy alguien en Excel
# (historia y datos FICTICIOS). Pega tal cual las primeras filas de los tres extractos del 30-nov,
# cada banco con su formato, y deja las columnas que se llenan a mano.
# Excel por COM SIEMPRE invisible; Edge sin ventana para la captura. No toca nada fuera de -Salida y de TEMP.
param(
    [string]$Salida = (Join-Path $PSScriptRoot '..\docs\capturas\antes_cruce_manual.png')
)
$ErrorActionPreference = 'Stop'
$repo = Resolve-Path (Join-Path $PSScriptRoot '..')
$entrada = Join-Path $repo 'datos\ejemplo\entrada'
$tmp = Join-Path ([IO.Path]::GetTempPath()) 'pad_antes'
New-Item -ItemType Directory -Force $tmp | Out-Null
New-Item -ItemType Directory -Force (Split-Path $Salida) | Out-Null

function Leer-Filas($archivo, $sep, $enc, $n) {
    $texto = [IO.File]::ReadAllText((Join-Path $entrada $archivo), $enc)
    $lineas = $texto -split "`r?`n" | Where-Object { $_.Trim() -ne '' }
    $lineas | Select-Object -Skip 1 -First $n | ForEach-Object { , ($_ -split [regex]::Escape($sep)) }
}
$utf8 = New-Object Text.UTF8Encoding $false
$ansi = [Text.Encoding]::GetEncoding(1252)
$bloques = @(
    @{ Banco = 'Banco Uno';  Filas = (Leer-Filas 'BANCO_UNO_FICTICIO_20261130.csv'  ';'  $utf8 5) },
    @{ Banco = 'Banco Dos';  Filas = (Leer-Filas 'BANCO_DOS_FICTICIO_20261130.csv'  ','  $utf8 5) },
    @{ Banco = 'Banco Tres'; Filas = (Leer-Filas 'BANCO_TRES_FICTICIO_20261130.csv' "`t" $ansi 5) }
)
$notas = @('buscar en cartera', '¿ya se había pagado?', '', 'revisar con tesorería', '¿es la misma factura?')

$xl = New-Object -ComObject Excel.Application
$xl.Visible = $false
$xl.DisplayAlerts = $false
try {
    $wb = $xl.Workbooks.Add()
    $ws = $wb.Worksheets.Item(1)
    $ws.Name = 'Cruce 30-nov'
    $ws.Cells.Item(1, 1).Value2 = 'Cruce de recaudos 30-nov (a mano) · Distribuidora Páramo Alto S.A.S. · DATOS FICTICIOS'
    $ws.Cells.Item(1, 1).Font.Bold = $true
    $titulos = 'Banco', 'Fecha', 'Valor', 'Moneda', 'Referencia', 'Factura en cartera', 'Saldo', 'Diferencia', 'Nota'
    for ($c = 0; $c -lt $titulos.Count; $c++) {
        $ws.Cells.Item(3, $c + 1).Value2 = $titulos[$c]
        $ws.Cells.Item(3, $c + 1).Font.Bold = $true
    }
    $ws.Range('A:E').NumberFormat = '@'
    $f = 4; $i = 0
    foreach ($b in $bloques) {
        foreach ($fila in $b.Filas) {
            $ws.Cells.Item($f, 1).Value2 = $b.Banco
            $ws.Cells.Item($f, 2).Value2 = $fila[0]
            $ws.Cells.Item($f, 3).Value2 = $fila[1]
            $ws.Cells.Item($f, 4).Value2 = $fila[2]
            $ws.Cells.Item($f, 5).Value2 = $fila[3]
            $ws.Cells.Item($f, 6).Value2 = '?'
            $ws.Cells.Item($f, 9).Value2 = $notas[$i % $notas.Count]
            if ($i % 3 -eq 1) { $ws.Range("A$($f):I$($f)").Interior.Color = 0x99FFFF }  # resaltado amarillo a mano
            $f++; $i++
        }
    }
    $ws.Range("A3:I$($f - 1)").Borders.LineStyle = 1
    $anchos = 12, 12, 15, 9, 13, 18, 12, 12, 26
    for ($c = 0; $c -lt $anchos.Count; $c++) { $ws.Columns.Item($c + 1).ColumnWidth = $anchos[$c] }
    $html = Join-Path $tmp 'antes.htm'
    $wb.SaveAs($html, 44)   # xlHtml
    $wb.Close($false)
} finally {
    $xl.Quit()
    [Runtime.InteropServices.Marshal]::ReleaseComObject($xl) | Out-Null
}

$edge = @("${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe", "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe") |
    Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $edge) { Write-Host 'ANTES: Edge no está; queda el HTML en' $html; exit 2 }
$perfil = Join-Path $tmp 'edge'
$url = 'file:///' + ($html -replace '\\', '/')
& $edge --headless=new --disable-gpu "--user-data-dir=$perfil" --hide-scrollbars "--screenshot=$Salida" --window-size=1060,440 $url | Out-Null
Start-Sleep -Seconds 2
if (Test-Path $Salida) { Write-Host "ANTES: OK · $Salida" } else { Write-Host 'ANTES: no se pudo hacer la captura'; exit 1 }
