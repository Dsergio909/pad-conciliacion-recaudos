<#
.SYNOPSIS
  Deja la carpeta de ejecución (raiz_demo de config.txt) en un estado conocido antes de cada corrida.

  -Escenario limpio   : vacía entrada, procesados, cuarentena, salida, trabajo y las huellas;
                        copia los extractos y la cartera de ejemplo. La bitácora se conserva.
  -Escenario repetido : NO borra nada; vuelve a copiar los mismos extractos a entrada\
                        (el flujo debe reconocerlos por la huella y no contarlos dos veces).
  -Escenario fallas   : como limpio, y además copia config.fallas.txt a control\config_escenario.txt
                        (URL de la TRM que no existe).

  Si config.txt no existe, lo crea desde config.ejemplo.txt cambiando {REPO} por la carpeta del repo.
  Solo borra dentro de una carpeta que lleve la marca .pad_demo (la crea este script).
#>
param(
    [ValidateSet('limpio', 'repetido', 'fallas')]
    [string]$Escenario = 'limpio',
    [string]$Config = ''
)
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$utf8 = New-Object System.Text.UTF8Encoding $false

if (-not $Config) { $Config = Join-Path $repo 'config.txt' }
if (-not (Test-Path $Config)) {
    $plantilla = [IO.File]::ReadAllText((Join-Path $repo 'config.ejemplo.txt'), [Text.Encoding]::UTF8)
    [IO.File]::WriteAllText($Config, $plantilla.Replace('{REPO}', $repo), $utf8)
    Write-Output "Creado $Config desde config.ejemplo.txt"
}
$cfg = [IO.File]::ReadAllText($Config, [Text.Encoding]::UTF8)
$m = [regex]::Match($cfg, '(?m)^raiz_demo=(.*)$')
if (-not $m.Success) { throw "config.txt no tiene raiz_demo" }
$raiz = $m.Groups[1].Value.Trim().Replace('{REPO}', $repo)

$marca = Join-Path $raiz '.pad_demo'
if ((Test-Path $raiz) -and (Get-ChildItem $raiz -Force | Select-Object -First 1) -and -not (Test-Path $marca)) {
    throw "La carpeta $raiz ya existe, tiene archivos y no es una carpeta de demo (falta .pad_demo). No toco nada."
}
$carpetas = 'entrada', 'cartera', 'procesados', 'cuarentena', 'salida', 'trabajo', 'control'
foreach ($c in $carpetas) { New-Item -ItemType Directory -Force -Path (Join-Path $raiz $c) | Out-Null }
if (-not (Test-Path $marca)) { [IO.File]::WriteAllText($marca, "Carpeta de ejecución de pad-conciliacion-recaudos (se puede vaciar)`r`n", $utf8) }

if ($Escenario -ne 'repetido') {
    foreach ($c in 'entrada', 'procesados', 'cuarentena', 'salida', 'trabajo') {
        Get-ChildItem (Join-Path $raiz $c) -File -Force | Remove-Item -Force
    }
    foreach ($f in 'procesados.csv', 'corrida.txt', 'config_escenario.txt') {
        $p = Join-Path $raiz "control\$f"
        if (Test-Path $p) { Remove-Item $p -Force }
    }
}
$escenarioCfg = Join-Path $raiz 'control\config_escenario.txt'
if ($Escenario -eq 'fallas') {
    Copy-Item (Join-Path $repo 'config.fallas.txt') $escenarioCfg -Force
} elseif (Test-Path $escenarioCfg) {
    Remove-Item $escenarioCfg -Force
}

Copy-Item (Join-Path $repo 'datos\ejemplo\entrada\*.csv') (Join-Path $raiz 'entrada') -Force
Copy-Item (Join-Path $repo 'datos\ejemplo\cartera\cartera_abierta.csv') (Join-Path $raiz 'cartera') -Force
Copy-Item (Join-Path $repo 'sql\schema.ini') (Join-Path $raiz 'trabajo') -Force

$n = (Get-ChildItem (Join-Path $raiz 'entrada') -Filter *.csv).Count
Write-Output "PREPARAR: escenario $Escenario · $n extractos en entrada · raiz_demo lista"
