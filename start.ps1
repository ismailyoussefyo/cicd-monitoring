# Start the monitoring stack on Windows. Demo data needs no GitHub token.
param(
    [ValidateSet("demo", "live", "failure", "recovery", "healthy", "stop")]
    [string]$Mode = "demo"
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$env:Path = "$env:ProgramFiles\Docker\Docker\resources\bin;$env:Path"

function Assert-Docker {
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
        throw "Docker is not installed. Install Docker Desktop, start it, then run this script again."
    }
    docker info --format "{{.ServerVersion}}" | Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw "Docker Desktop is installed but the engine is not running. Start Docker Desktop and wait until it says it is running."
    }
}

if ($Mode -in @("failure", "recovery", "healthy")) {
    Set-Content -Path "demo\scenario" -Value $Mode -NoNewline
    Add-Content -Path "demo\scenario" -Value ""
    Write-Host "Demo set to $Mode"
    exit 0
}

Assert-Docker

if ($Mode -eq "stop") {
    docker compose -p ismail-demo down
    docker compose -p ismail-live down
    exit $LASTEXITCODE
}

$env:MODE = $Mode
$env:COMPOSE_FILE = "compose.yaml"
if ($Mode -eq "live") {
    if (-not (Test-Path ".secrets\github_token") -or -not (Get-Item ".secrets\github_token").Length) {
        throw "Missing .secrets\github_token"
    }
    docker compose -p ismail-demo down
    $env:COMPOSE_FILE = "compose.yaml;live.yaml"
} else {
    docker compose -p ismail-live down
}

docker compose -p "ismail-$Mode" up -d --build
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host "Preview http://localhost:9108"
Write-Host "Grafana http://localhost:3000/d/ismail-ci"
Write-Host "Prometheus http://localhost:9090"
