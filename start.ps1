# Starts the whole SLEP app (data-collector + language-learning) with one command.
#   .\start.ps1          start everything, model-service on CPU
#   .\start.ps1 -Gpu     start everything, model-service on NVIDIA GPU
#   .\start.ps1 -Down    stop all containers
# Same service list as `make up` in the Makefile.
param(
    [switch]$Gpu,
    [switch]$Down
)

Set-Location $PSScriptRoot

docker info *> $null
if ($LASTEXITCODE -ne 0) {
    Write-Host 'Docker is not running. Start Docker Desktop and try again.' -ForegroundColor Red
    exit 1
}

if ($Down) {
    docker compose down
    exit $LASTEXITCODE
}

$services = @(
    's3-dev', 'redis', 'postgres',
    'data-collection-api', 'data-collection-worker', 'data-collection-flower', 'data-collection-frontend',
    'language-learning-api', 'language-learning-frontend', 'model-service', 'architecture-docs'
)

$composeFiles = @('-f', 'docker-compose.yml')
if ($Gpu) {
    $composeFiles += @('-f', 'docker-compose.gpu.yml')
}

# --wait fails the command if any container does not come up
docker compose @composeFiles up -d --build --wait @services
if ($LASTEXITCODE -ne 0) {
    Write-Host 'Some containers failed to start. Check: docker compose ps -a / docker compose logs <service>' -ForegroundColor Red
    exit $LASTEXITCODE
}

Write-Host ''
Write-Host 'SLEP is running:' -ForegroundColor Green
Write-Host '  Data collector:     https://localhost:3444'
Write-Host '  Language learning:  https://localhost:3443/login'
Write-Host '  Architecture docs:  http://localhost:8088'
Write-Host '  Celery Flower:      http://localhost:5555'
Write-Host 'Stop with: .\start.ps1 -Down'
