$ErrorActionPreference = "Stop"
Write-Host "Running Package 4 review and visualization tests..." -ForegroundColor Cyan
python -m pytest -q tests/test_package4.py
if ($LASTEXITCODE -ne 0) { throw "Package 4 tests failed." }
Write-Host "Running full application test suite..." -ForegroundColor Cyan
python -m pytest -q
if ($LASTEXITCODE -ne 0) { throw "Full test suite failed." }
python -m person1_app --help | Select-String -Pattern "review|overlay" | Out-Null
if ($LASTEXITCODE -ne 0) { throw "CLI Package 4 commands missing." }
Write-Host "Package 4 verification passed." -ForegroundColor Green
