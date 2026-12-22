<#
.SYNOPSIS
  Prueba sql\conciliar.sql y sql\sin_trm.sql FUERA de PAD, con la misma cadena de conexión que usa
  el flujo, y compara el resultado fila por fila contra el oráculo (verificar.py).

  1. verificar.py --intermedios escribe movimientos.csv, trm.csv y cartera_abierta.csv
     como los deja el flujo, más el schema.ini del repo.
  2. Ejecuta el SQL con System.Data.OleDb (la misma capa OLE DB que usa «Open SQL connection»
     con el tipo de conexión OLE DB/ODBC) y escribe el resultado en CSV.
  3. verificar.py --comparar-conciliacion lo compara contra el oráculo.
  4. Prueba aparte: que el schema.ini manda sobre la configuración regional (DecimalSymbol).

  Uso:  powershell -NoProfile -ExecutionPolicy Bypass -File herramientas\probar_sql.ps1
#>
param(
    [string]$Carpeta = "",
    [string]$Config = ""
)
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
if (-not $Carpeta) { $Carpeta = Join-Path ([IO.Path]::GetTempPath()) 'pad_conciliacion_prueba_sql\trabajo' }
if (-not $Config) {
    $Config = Join-Path $repo 'config.txt'
    if (-not (Test-Path $Config)) { $Config = Join-Path $repo 'config.ejemplo.txt' }
}
if (-not [Environment]::Is64BitProcess) {
    Write-Output 'PROBAR_SQL: FALLO · hay que correrlo en PowerShell de 64 bits (PAD es de 64 bits).'
    exit 2
}
# El proveedor de la cadena del flujo tiene que estar registrado; si no, se dice claro en vez de caer en Open().
$proveedor = 'Microsoft.ACE.OLEDB.16.0'
$registrados = (New-Object System.Data.OleDb.OleDbEnumerator).GetElements() | ForEach-Object { $_.SOURCES_NAME }
if ($registrados -notcontains $proveedor) {
    Write-Output "PROBAR_SQL: FALLO · falta el proveedor $proveedor de 64 bits (viene con Office de 64 bits; si no, Microsoft Access Database Engine 2016 Redistributable de 64 bits)."
    exit 2
}

function Leer-Clave([string]$texto, [string]$clave) {
    $m = [regex]::Match($texto, "(?m)^$clave=(.*)$")
    if (-not $m.Success) { throw "Falta la clave $clave en $Config" }
    return $m.Groups[1].Value.Trim()
}

$cfgTexto = [IO.File]::ReadAllText($Config, [Text.Encoding]::UTF8)
$tolCop = Leer-Clave $cfgTexto 'tolerancia_cop'
$tolPct = Leer-Clave $cfgTexto 'tolerancia_usd_pct'

# Mismo tratamiento que hace el flujo: quitar comentarios y reemplazar marcadores.
function Leer-Sql([string]$nombre) {
    $t = [IO.File]::ReadAllText((Join-Path $repo "sql\$nombre"), [Text.Encoding]::UTF8)
    $t = [regex]::Replace($t, '--[^\r\n]*', '')
    return $t.Replace('{TOL_COP}', $tolCop).Replace('{TOL_USD_PCT}', $tolPct)
}
$sql = Leer-Sql 'conciliar.sql'
$sqlSinTrm = Leer-Sql 'sin_trm.sql'
$cadenaMostrar = 'Provider=Microsoft.ACE.OLEDB.16.0;Data Source=<raiz_demo>\trabajo\;Extended Properties="text;HDR=Yes;FMT=Delimited"'

# Corre una consulta con la cadena EXACTA del flujo (DISENO_ACCIONES.md, Conciliar) y la deja en CSV.
function Correr-Sql([string]$Dir, [string]$Consulta, [string]$Archivo) {
    $cadena = "Provider=Microsoft.ACE.OLEDB.16.0;Data Source=$Dir\;Extended Properties=`"text;HDR=Yes;FMT=Delimited`""
    $con = New-Object System.Data.OleDb.OleDbConnection $cadena
    $tabla = New-Object System.Data.DataTable
    try {
        $con.Open()
        $da = New-Object System.Data.OleDb.OleDbDataAdapter($Consulta, $con)
        [void]$da.Fill($tabla)
    } finally { $con.Close() }
    $salida = Join-Path $Dir $Archivo
    $sb = New-Object System.Text.StringBuilder
    [void]$sb.AppendLine((($tabla.Columns | ForEach-Object { $_.ColumnName }) -join ';'))
    foreach ($fila in $tabla.Rows) {
        # Un texto con comillas o con ; va entre comillas, como en cualquier CSV: si no, leer_csv lo parte mal.
        $vals = foreach ($c in $tabla.Columns) {
            $x = if ($fila[$c] -is [DBNull]) { '' } else { [string]$fila[$c] }
            if ($x -match '["";\r\n]') { '"' + $x.Replace('"', '""') + '"' } else { $x }
        }
        [void]$sb.AppendLine(($vals -join ';'))
    }
    [IO.File]::WriteAllText($salida, $sb.ToString(), (New-Object System.Text.UTF8Encoding $true))
    return @{ Ruta = $salida; Filas = $tabla.Rows.Count }
}

# Escribe los intermedios, corre conciliar.sql y sin_trm.sql y compara los dos contra el oráculo.
# $Extra = @('--bordes') para los casos borde.
function Probar-Conjunto([string]$Dir, [string[]]$Extra) {
    New-Item -ItemType Directory -Force -Path $Dir | Out-Null
    & py -3.12 (Join-Path $repo 'verificar.py') --config $Config --intermedios $Dir @Extra | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'verificar.py --intermedios falló' }
    $conc = Correr-Sql $Dir $sql 'conciliacion_sql.csv'
    $comp = & py -3.12 (Join-Path $repo 'verificar.py') --config $Config --comparar-conciliacion $conc.Ruta @Extra
    $okConc = ($LASTEXITCODE -eq 0)
    $st = Correr-Sql $Dir $sqlSinTrm 'sin_trm_sql.csv'
    $compSt = & py -3.12 (Join-Path $repo 'verificar.py') --config $Config --comparar-sin-trm $st.Ruta @Extra
    $okSt = ($LASTEXITCODE -eq 0)
    return @{ Ok = ($okConc -and $okSt); Texto = $comp; TextoSinTrm = $compSt; Filas = $conc.Filas; FilasSinTrm = $st.Filas }
}

function Difs($texto) { ([regex]::Match(($texto -join "`n"), '(\d+) diferencias')).Groups[1].Value }

$datos = Probar-Conjunto $Carpeta @()
$datos.Texto | ForEach-Object { Write-Output $_ }
$datos.TextoSinTrm | ForEach-Object { Write-Output $_ }
# Casos borde: tolerancia exacta y un peso por fuera (COP y USD), duplicado en otro archivo y en otro banco,
# ids vacíos, un pago en USD sin TRM vigente seguido del mismo id en pesos y descripciones con comillas.
$bordes = Probar-Conjunto (Join-Path (Split-Path $Carpeta -Parent) 'bordes') @('--bordes')
$bordes.Texto | ForEach-Object { Write-Output "bordes: $_" }
$bordes.TextoSinTrm | ForEach-Object { Write-Output "bordes: $_" }
$comparacion = $datos.Texto
$okComparar = $datos.Ok -and $bordes.Ok
$difsBordes = Difs $bordes.Texto

# Prueba de configuración regional: un archivo con PUNTO decimal y DecimalSymbol=. en su schema.ini.
# En un Windows en español (coma decimal), si el valor sale 1234,56 el schema.ini manda.
$reg = Join-Path (Split-Path $Carpeta -Parent) 'prueba_regional'
New-Item -ItemType Directory -Force -Path $reg | Out-Null
[IO.File]::WriteAllText((Join-Path $reg 'punto.csv'), "valor;fecha`r`n1234.56;2026-12-01`r`n", (New-Object System.Text.UTF8Encoding $false))
[IO.File]::WriteAllText((Join-Path $reg 'schema.ini'), "[punto.csv]`r`nColNameHeader=True`r`nFormat=Delimited(;)`r`nDecimalSymbol=.`r`nDateTimeFormat=yyyy-mm-dd`r`nCol1=valor Double`r`nCol2=fecha DateTime`r`n", [Text.Encoding]::ASCII)
$con2 = New-Object System.Data.OleDb.OleDbConnection ("Provider=Microsoft.ACE.OLEDB.16.0;Data Source=$reg\;Extended Properties=`"text;HDR=Yes;FMT=Delimited`"")
$t2 = New-Object System.Data.DataTable
try { $con2.Open(); [void](New-Object System.Data.OleDb.OleDbDataAdapter('SELECT valor * 100 AS v, Month(fecha) AS mes FROM [punto.csv]', $con2)).Fill($t2) } finally { $con2.Close() }
$okRegional = ([double]$t2.Rows[0]['v'] -eq 123456) -and ([int]$t2.Rows[0]['mes'] -eq 12)
$sepSistema = (Get-Culture).NumberFormat.NumberDecimalSeparator

Write-Output "Cadena: $cadenaMostrar"
Write-Output ("Regional: separador decimal de Windows «{0}»; archivo «1234.56» con DecimalSymbol=. leído (×100) como {1} y mes {2} -> {3}" -f $sepSistema, $t2.Rows[0]['v'], $t2.Rows[0]['mes'], $(if ($okRegional) { 'el schema.ini manda' } else { 'NO lo respeta' }))
$estado = if ($okComparar -and $okRegional) { 'OK' } else { 'FALLO' }
$filasEsperadas = ([regex]::Match(($comparacion -join "`n"), '(\d+) filas esperadas')).Groups[1].Value
$difs = ([regex]::Match(($comparacion -join "`n"), '(\d+) diferencias')).Groups[1].Value
Write-Output ("PROBAR_SQL: {0} · ACE OLEDB 16.0 (64 bits) · filas SQL {1} · filas oráculo {2} · diferencias {3} · sin_trm {7} fila(s), {8} diferencias · casos borde {5} filas, {6} diferencias, sin_trm {9} fila(s), {10} diferencias · DecimalSymbol del schema.ini {4}" -f $estado, $datos.Filas, $filasEsperadas, $difs, $(if ($okRegional) { 'respetado' } else { 'ignorado' }), $bordes.Filas, $difsBordes, $datos.FilasSinTrm, (Difs $datos.TextoSinTrm), $bordes.FilasSinTrm, (Difs $bordes.TextoSinTrm))
if ($estado -ne 'OK') { exit 1 }
