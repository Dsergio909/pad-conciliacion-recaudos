<#
.SYNOPSIS
  Quita de un .xlsx los datos del PC que Excel guarda solo: el nombre de la cuenta de Office
  (docProps/core.xml: dc:creator y cp:lastModifiedBy) y la carpeta donde se guardó
  (xl/workbook.xml: x15ac:absPath). Lo llama crear_plantilla.ps1 después de guardar.
  No abre Excel: edita el .zip por dentro.
#>
param([Parameter(Mandatory)] [string]$Archivo)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.IO.Compression, System.IO.Compression.FileSystem
$utf8 = New-Object System.Text.UTF8Encoding $false
$zip = [IO.Compression.ZipFile]::Open($Archivo, 'Update')
try {
    $cambios = @{
        'docProps/core.xml' = { param($t) $t -replace '<dc:creator>[^<]*</dc:creator>', '<dc:creator>pad-conciliacion-recaudos</dc:creator>' -replace '<cp:lastModifiedBy>[^<]*</cp:lastModifiedBy>', '<cp:lastModifiedBy>pad-conciliacion-recaudos</cp:lastModifiedBy>' }
        'xl/workbook.xml'   = { param($t) $t -replace '<mc:AlternateContent[^>]*><mc:Choice Requires="x15"><x15ac:absPath [^>]*/></mc:Choice></mc:AlternateContent>', '' }
    }
    foreach ($nombre in $cambios.Keys) {
        $entrada = $zip.GetEntry($nombre)
        if (-not $entrada) { continue }
        $lector = New-Object IO.StreamReader($entrada.Open(), $utf8)
        $texto = $lector.ReadToEnd(); $lector.Close()
        $nuevo = & $cambios[$nombre] $texto
        if ($nuevo -ne $texto) {
            $entrada.Delete()
            $escritor = New-Object IO.StreamWriter($zip.CreateEntry($nombre).Open(), $utf8)
            $escritor.Write($nuevo); $escritor.Close()
        }
    }
} finally { $zip.Dispose() }
Write-Output "LIMPIAR_XLSX: $(Split-Path $Archivo -Leaf) sin nombre de cuenta ni carpeta"
