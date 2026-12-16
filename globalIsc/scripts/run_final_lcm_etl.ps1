[CmdletBinding()]
param(
    [string]$Container = "dataia-local-backend",
    [string]$ConfirmDb,
    [switch]$Apply,
    [switch]$ResetLocal,
    [switch]$Verify
)

$ErrorActionPreference = "Stop"
$root = (Resolve-Path (Join-Path $PSScriptRoot "../..")).Path
$info = docker inspect $Container | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or -not $info) { throw "Contenedor no disponible." }
$labels = $info[0].Config.Labels
if ($labels.'com.docker.compose.service' -ne "web" -or
    $labels.'com.docker.compose.project.working_dir'.TrimEnd('\','/') -ine $root.TrimEnd('\','/')) {
    throw "El servicio web no pertenece a este proyecto local."
}
if ($Apply -ne $ResetLocal -or ($Apply -and (-not $ConfirmDb -or $Verify))) {
    throw "Use -Apply -ResetLocal -ConfirmDb NOMBRE o solo -Verify."
}

$options = @()
if ($Verify) { $options += "--verify" }
if ($Apply) {
    $run = "lcm-" + [guid]::NewGuid().ToString('N')
    $options += @("--apply", "--reset", "--confirm-db", $ConfirmDb, "--output", "/tmp/$run")
}

docker exec $Container bash scripts/run_final_lcm_etl.sh @options
$status = $LASTEXITCODE
if ($Apply) {
    docker exec $Container test -d "/tmp/$run"
    if ($LASTEXITCODE -eq 0) {
        $target = Join-Path $root "backups/$run"
        New-Item -Type Directory -Path $target -Force | Out-Null
        docker cp "${Container}:/tmp/$run/." $target
        if ($LASTEXITCODE -ne 0) { throw "Recupere /tmp/$run del contenedor antes de recrearlo." }
        Write-Host "Archivos privados en $target"
    }
}
if ($status -ne 0) { throw "ETL incompleto. Revise la salida y el respaldo antes de continuar." }
