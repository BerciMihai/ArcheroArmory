$ErrorActionPreference = "Stop"
$Python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $Python)) {
    throw "Virtual environment not found. Run: py -m venv .venv; .\.venv\Scripts\python.exe -m pip install -r requirements.txt"
}

Push-Location $PSScriptRoot
try {
    & $Python -m alembic upgrade head
    if ($LASTEXITCODE -ne 0) { throw "Alembic migration failed." }

    $ConfigJson = & $Python -c "import json; from app.config import settings; print(json.dumps({'host': settings.host, 'port': settings.port}))"
    if ($LASTEXITCODE -ne 0) { throw "Application settings could not be loaded." }
    $Config = $ConfigJson | ConvertFrom-Json

    & $Python -m uvicorn app.main:app --host $Config.host --port $Config.port
} finally {
    Pop-Location
}
