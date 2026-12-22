<#
.SYNOPSIS
  Corre el flujo PAD_Conciliacion_Recaudos de punta a punta y lo verifica.

  0. Revisa la cartera: si un renglón tiene un número impar de comillas, dice cuál y no sigue.
  1. preparar_demo.ps1 deja la carpeta de ejecución en un estado conocido.
  2. Crea un GUID y lo escribe en control\corrida.txt (el flujo lo lee de ahí: no usa variables de entrada).
  3. Lanza el flujo con la URL de Microsoft:
       ms-powerautomate:/console/flow/run?workflowName=PAD_Conciliacion_Recaudos&runId=<GUID>
     Versión de Microsoft Store: Start-Process con la URL.
     Versión MSI: PAD.Console.Host.exe con la URL.
  4. Espera, con un tiempo máximo, a que la bitácora tenga una fila con ese GUID.
  5. Corre verificar.py y muestra su línea final.

  -Escenario fallas mantiene abierto un extracto con un FileStream exclusivo mientras corre el flujo,
  y preparar_demo.ps1 deja una URL de TRM que no existe. No toca la red ni ningún ajuste del PC.

  Power Automate muestra un diálogo de confirmación antes de correr un flujo lanzado por URL.
  Se deja ENCENDIDO a propósito (Microsoft advierte que apagarlo es un riesgo): hay que pulsar «Ejecutar».

  Códigos de salida: 0 verificado sin diferencias · 1 hubo diferencias · 3 PAD no está instalado completo
                     · 4 se acabó el tiempo de espera · 5 preparado sin lanzar (-SinLanzar)
                     · 6 la cartera tiene una comilla suelta (no se preparó ni se lanzó nada).
#>
param(
    [ValidateSet('limpio', 'repetido', 'fallas')]
    [string]$Escenario = 'limpio',
    [int]$EsperaMaxSegundos = 600,
    [string]$Config = '',
    [string]$Flujo = 'PAD_Conciliacion_Recaudos',
    # Para las pruebas sin PAD: prepara y detecta, pero NO lanza nada (sale con código 5).
    [switch]$SinLanzar,
    # Para las pruebas: se comporta como si solo estuviera el lanzador de Windows.
    [switch]$SimularSinPAD
)
$ErrorActionPreference = 'Stop'
$repo = $PSScriptRoot
if (-not $Config) { $Config = Join-Path $repo 'config.txt' }
$utf8 = New-Object System.Text.UTF8Encoding $false

# ---- Freno: una comilla suelta en la cartera puede hacer que el SQL pierda facturas sin dar error ----
# Se revisa el archivo del que preparar_demo.ps1 saca la copia que lee el flujo. verificar.py revisa lo mismo al final.
$avisoComilla = 'tiene una comilla suelta (un número impar de comillas). Quítala, o deja el nombre entre comillas y con la de adentro doble: "Tubos 2"" y codos". Después vuelve a correr.'
$cartera = 'datos\ejemplo\cartera\cartera_abierta.csv'
$n = 0; $malas = 0
foreach ($renglon in [IO.File]::ReadAllLines((Join-Path $repo $cartera), [Text.Encoding]::UTF8)) {
    $n++
    if (($renglon.Split('"').Count - 1) % 2) { $malas++; Write-Output "CARTERA: $cartera, línea ${n}: $avisoComilla" }
}
if ($malas) {
    Write-Output 'LANZAR: no se preparó ni se lanzó nada (cartera con comillas sueltas).'
    exit 6
}

& (Join-Path $repo 'herramientas\preparar_demo.ps1') -Escenario $Escenario -Config $Config
$cfg = [IO.File]::ReadAllText($Config, [Text.Encoding]::UTF8)
$raiz = [regex]::Match($cfg, '(?m)^raiz_demo=(.*)$').Groups[1].Value.Trim().Replace('{REPO}', $repo)

$guid = [guid]::NewGuid().ToString()
[IO.File]::WriteAllText((Join-Path $raiz 'control\corrida.txt'), $guid, $utf8)
Write-Output "CORRIDA: $guid escrita en control\corrida.txt"

# ---- ¿Qué Power Automate hay? ----
function Buscar-PAD {
    $msi = 'C:\Program Files (x86)\Power Automate Desktop\dotnet\PAD.Console.Host.exe'
    if (Test-Path $msi) { return @{ Tipo = 'MSI'; Exe = $msi; Version = (Get-Item $msi).VersionInfo.ProductVersion } }
    $pkg = Get-AppxPackage -Name 'Microsoft.PowerAutomateDesktop' -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($pkg) {
        $consola = Get-ChildItem -Path $pkg.InstallLocation -Filter 'PAD.Console.Host.exe' -Recurse -ErrorAction SilentlyContinue |
            Select-Object -First 1
        if ($consola) { return @{ Tipo = 'Store'; Exe = $consola.FullName; Version = $pkg.Version.ToString() } }
        return @{ Tipo = 'Lanzador'; Exe = $null; Version = $pkg.Version.ToString() }
    }
    return @{ Tipo = 'Ninguno'; Exe = $null; Version = '' }
}
$pad = Buscar-PAD
if ($SimularSinPAD) { $pad = @{ Tipo = 'Lanzador'; Exe = $null; Version = '1.0 (simulado)' } }
if ($pad.Tipo -in 'Ninguno', 'Lanzador') {
    $detalle = if ($pad.Tipo -eq 'Lanzador') { "solo está el lanzador de Windows (Microsoft.PowerAutomateDesktop $($pad.Version)), sin la consola ni el diseñador" } else { 'no está instalado' }
    Write-Output "PAD: no se puede correr el flujo: Power Automate for desktop $detalle."
    Write-Output 'PAD: instálalo gratis desde Microsoft Store («Power Automate»), inicia sesión y crea el flujo (README, «Cómo reproducirlo»).'
    Write-Output "LANZAR: escenario $Escenario preparado, sin correr (PAD incompleto)."
    exit 3
}

if ($SinLanzar) {
    Write-Output "PAD ($($pad.Tipo) $($pad.Version)) encontrado. LANZAR: escenario $Escenario preparado, sin lanzar (-SinLanzar)."
    exit 5
}

# ---- Escenario fallas: bloquear un extracto mientras corre ----
$bloqueo = $null
if ($Escenario -eq 'fallas') {
    $bloqueado = Join-Path $raiz 'entrada\BANCO_DOS_FICTICIO_20261204.csv'
    $bloqueo = [IO.File]::Open($bloqueado, 'Open', 'Read', 'None')
    Write-Output "FALLAS: $(Split-Path $bloqueado -Leaf) abierto en exclusiva mientras corre el flujo"
}

try {
    $url = "ms-powerautomate:/console/flow/run?workflowName=$Flujo&runId=$guid"
    if ($pad.Tipo -eq 'MSI') { Start-Process -FilePath $pad.Exe -ArgumentList "`"$url`"" }
    else { Start-Process $url }
    Write-Output "PAD ($($pad.Tipo) $($pad.Version)): flujo lanzado. Pulsa «Ejecutar» en el diálogo de confirmación."

    $bitacora = Join-Path $raiz 'control\bitacora.csv'
    $limite = (Get-Date).AddSeconds($EsperaMaxSegundos)
    $listo = $false
    while ((Get-Date) -lt $limite) {
        if ((Test-Path $bitacora) -and (Select-String -Path $bitacora -SimpleMatch $guid -Quiet)) { $listo = $true; break }
        Start-Sleep -Seconds 3
    }
} finally {
    if ($bloqueo) { $bloqueo.Dispose() }
}
if (-not $listo) {
    Write-Output "LANZAR: pasaron $EsperaMaxSegundos s y la bitácora no tiene la corrida $guid."
    exit 4
}
& py -3.12 (Join-Path $repo 'verificar.py') --config $Config --escenario $Escenario --id-corrida $guid
exit $LASTEXITCODE
