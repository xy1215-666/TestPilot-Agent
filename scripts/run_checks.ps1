$ErrorActionPreference = "Stop"
$env:PYTHONPATH = "src"
uv run python -m pytest -q
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
uv run python -m compileall -q src
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
node --check frontend/app.js
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
node --check frontend/workspace.js
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
node --check frontend/review.js
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
node --check frontend/intelligence.js
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
node --check frontend/decisions.js
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
node --check frontend/retrospective.js
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host "All checks passed"
