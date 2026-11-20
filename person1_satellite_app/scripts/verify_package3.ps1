$ErrorActionPreference = "Stop"
$Python = if (Test-Path ".venv-person1\Scripts\python.exe") { ".venv-person1\Scripts\python.exe" } else { "python" }
Write-Host "Running Package 3 integration tests..." -ForegroundColor Cyan
& $Python -m pytest -q tests/test_package3.py
if ($LASTEXITCODE -ne 0) { throw "Package 3 tests failed" }
Write-Host "Checking CLI commands..." -ForegroundColor Cyan
& $Python -m person1_app --help
if ($LASTEXITCODE -ne 0) { throw "CLI check failed" }
Write-Host "Package 3 verification passed." -ForegroundColor Green
