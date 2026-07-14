$ErrorActionPreference = "Stop"
$Python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $Python)) {
    throw "Mediul virtual nu există. Rulează: py -m venv .venv; .\.venv\Scripts\python.exe -m pip install -r requirements.txt"
}

& $Python -m alembic upgrade head
& $Python -m uvicorn app.main:app --host 127.0.0.1 --port 8092

