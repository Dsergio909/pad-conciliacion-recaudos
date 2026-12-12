<#
.SYNOPSIS
  Prueba, SIN Power Automate, todo lo que lanzar.ps1 y preparar_demo.ps1 hacen antes de correr el flujo.

  - preparar_demo deja las 7 carpetas, copia los 18 extractos, la cartera y el schema.ini.
  - lanzar.ps1 escribe un GUID válido en control\corrida.txt.
  - Si PAD no está completo, lanzar.ps1 sale con código 3 y un mensaje claro (no se queda esperando).
  - Escenario fallas: deja control\config_escenario.txt con la URL inválida; limpio la quita.
  - Escenario repetido: no borra lo que ya estaba (la huella de una corrida anterior se conserva).
  - El bloqueo exclusivo funciona: con el FileStream abierto, Get-FileHash falla en OTRO proceso
    (como le pasaría al Run PowerShell script de PAD) y, al soltarlo, funciona.

  Usa una carpeta de demo temporal propia: no toca demo\ ni config.txt del repo.
#>
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$tmp = Join-Path ([IO.Path]::GetTempPath()) ('pad_conciliacion_prueba_lanzador_' + [guid]::NewGuid().ToString('N').Substring(0, 8))
New-Item -ItemType Directory -Path $tmp | Out-Null
$cfg = Join-Path $tmp 'config.txt'
$raiz = Join-Path $tmp 'demo'
$texto = [IO.File]::ReadAllText((Join-Path $repo 'config.ejemplo.txt'), [Text.Encoding]::UTF8).Replace('{REPO}\demo', $raiz).Replace('{REPO}', $repo)
[IO.File]::WriteAllText($cfg, $texto, (New-Object System.Text.UTF8Encoding $false))

$resultados = [ordered]@{}
function Anotar($nombre, [bool]$ok) { $script:resultados[$nombre] = $ok; Write-Output ("  [{0}] {1}" -f $(if ($ok) { 'ok' } else { 'FALLA' }), $nombre) }

try {
    # 1. limpio
    $salida = & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $repo 'lanzar.ps1') -Escenario limpio -Config $cfg -SinLanzar -SimularSinPAD
    $codigo = $LASTEXITCODE
    Anotar 'carpetas creadas' ((('entrada', 'cartera', 'procesados', 'cuarentena', 'salida', 'trabajo', 'control') | ForEach-Object { Test-Path (Join-Path $raiz $_) }) -notcontains $false)
    Anotar '18 extractos copiados' ((Get-ChildItem (Join-Path $raiz 'entrada') -Filter *.csv).Count -eq 18)
    Anotar 'cartera y schema.ini copiados' ((Test-Path (Join-Path $raiz 'cartera\cartera_abierta.csv')) -and (Test-Path (Join-Path $raiz 'trabajo\schema.ini')))
    $g = [IO.File]::ReadAllText((Join-Path $raiz 'control\corrida.txt'))
    Anotar 'GUID escrito en control\corrida.txt' ([guid]::TryParse($g, [ref][guid]::Empty))
    Anotar 'sin PAD completo sale con código 3 y mensaje claro' (($codigo -eq 3) -and (($salida -join "`n") -match 'PAD: no se puede correr el flujo'))
    $det = & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $repo 'lanzar.ps1') -Escenario limpio -Config $cfg -SinLanzar
    # Sin -SimularSinPAD manda lo que de verdad hay en el PC: 5 con «encontrado» si PAD está completo,
    # 3 con el mensaje de PAD incompleto si no. Otro código, o un código sin su mensaje, es falla.
    $codDet = $LASTEXITCODE; $txtDet = $det -join "`n"
    $padReal = if ($codDet -eq 5) { 'completo, código 5' } elseif ($codDet -eq 3) { 'incompleto, código 3' } else { "código $codDet" }
    Anotar "detecta el PAD real sin lanzar nada ($padReal)" ((($codDet -eq 5) -and ($txtDet -match 'encontrado')) -or (($codDet -eq 3) -and ($txtDet -match 'PAD: no se puede correr el flujo')))
    Anotar 'limpio no deja config de escenario' (-not (Test-Path (Join-Path $raiz 'control\config_escenario.txt')))

    # 2. repetido conserva lo anterior
    $huella = Join-Path $raiz 'control\procesados.csv'
    [IO.File]::WriteAllText($huella, "huella;archivo;id_corrida;fecha_proceso`r`nABC;x.csv;$g;04/12/2026 08:00:00`r`n")
    [void](& powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $repo 'lanzar.ps1') -Escenario repetido -Config $cfg -SinLanzar)
    Anotar 'repetido conserva las huellas anteriores' ((Test-Path $huella) -and ((Get-Content $huella).Count -eq 2))
    $g2 = [IO.File]::ReadAllText((Join-Path $raiz 'control\corrida.txt'))
    Anotar 'cada corrida tiene un GUID nuevo' ($g2 -ne $g)

    # 3. fallas
    [void](& powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $repo 'lanzar.ps1') -Escenario fallas -Config $cfg -SinLanzar)
    $esc = Join-Path $raiz 'control\config_escenario.txt'
    Anotar 'fallas deja la URL de TRM inválida' ((Test-Path $esc) -and ((Get-Content $esc -Raw) -match 'url_trm=https://trm\.invalid/'))
    Anotar 'fallas borra las huellas (empieza limpio)' (-not (Test-Path $huella))

    # 4. bloqueo exclusivo
    $archivo = Join-Path $raiz 'entrada\BANCO_DOS_FICTICIO_20261204.csv'
    $fs = [IO.File]::Open($archivo, 'Open', 'Read', 'None')
    try {
        $out = & powershell.exe -NoProfile -Command "try { (Get-FileHash -Algorithm SHA256 -LiteralPath '$archivo' -ErrorAction Stop).Hash } catch { 'BLOQUEADO' }"
        Anotar 'con el bloqueo, Get-FileHash falla en otro proceso' ((($out -join '') -match 'BLOQUEADO'))
    } finally { $fs.Dispose() }
    $out2 = & powershell.exe -NoProfile -Command "(Get-FileHash -Algorithm SHA256 -LiteralPath '$archivo').Hash"
    Anotar 'sin el bloqueo, la huella sale bien' ((($out2 -join '') -match '^[0-9A-F]{64}$'))
} finally {
    Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
}
$ok = ($resultados.Values | Where-Object { -not $_ }).Count -eq 0
$estadoPad = 'sin lanzar el flujo (-SinLanzar)'
Write-Output ("PROBAR_LANZADOR: {0} · {1}/{2} comprobaciones · {3}" -f $(if ($ok) { 'OK' } else { 'FALLO' }), ($resultados.Values | Where-Object { $_ }).Count, $resultados.Count, $estadoPad)
if (-not $ok) { exit 1 }
