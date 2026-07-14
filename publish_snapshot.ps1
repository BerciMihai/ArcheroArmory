$ErrorActionPreference = "Stop"
$Python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
$Snapshot = "shared/account_snapshot.json"

if (-not (Test-Path -LiteralPath $Python)) {
    throw "Virtual environment not found. Create it and install requirements first."
}

Push-Location $PSScriptRoot
try {
    & $Python -m app.export_snapshot
    if ($LASTEXITCODE -ne 0) { throw "Snapshot export failed." }

    git add -- $Snapshot
    git diff --cached --quiet -- $Snapshot
    if ($LASTEXITCODE -eq 0) {
        Write-Host "Snapshot has no semantic changes; nothing to publish."
        exit 0
    }

    git commit --only --message "Update shared account snapshot" -- $Snapshot
    if ($LASTEXITCODE -ne 0) { throw "Snapshot commit failed." }
    git push
    if ($LASTEXITCODE -ne 0) { throw "Snapshot push failed." }
} finally {
    Pop-Location
}
