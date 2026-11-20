$ErrorActionPreference = "Stop"
$App = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $App ".venv-person1\Scripts\python.exe"
if (-not (Test-Path $Python)) {
    throw "Person 1 virtual environment not found: $Python"
}
Set-Location $App
Write-Host "== Package 2 automated tests =="
& $Python -m pytest -q
if ($LASTEXITCODE -ne 0) { throw "Tests failed" }
Write-Host "== CLI help =="
& $Python -m person1_app --help
if ($LASTEXITCODE -ne 0) { throw "CLI help failed" }
Write-Host "== Detect command help =="
& $Python -m person1_app detect --help
if ($LASTEXITCODE -ne 0) { throw "Detect help failed" }
Write-Host "== Synthetic end-to-end test =="
& $Python scripts\create_synthetic_sar_scene.py --output data\satellite\processed\synthetic_test_scene.tif
if ($LASTEXITCODE -ne 0) { throw "Synthetic scene creation failed" }
& $Python -m person1_app detect --input data\satellite\processed\synthetic_test_scene.tif --detector cfar --guard-radius 2 --training-radius 8 --pfa 0.00001 --input-scale linear --output outputs\detections\synthetic_cfar_test.json --evidence-dir outputs\evidence\synthetic_test
if ($LASTEXITCODE -ne 0) { throw "Synthetic detection run failed" }
Write-Host "Package 2 verification completed. Inspect outputs/detections/synthetic_cfar_test.json."
