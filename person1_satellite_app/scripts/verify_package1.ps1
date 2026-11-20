$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$VenvPython = Join-Path $ProjectRoot '.venv-person1\Scripts\python.exe'

if (Test-Path $VenvPython) {
    $Python = $VenvPython
    Write-Host "Using existing virtual environment: $Python"
} else {
    $Python = (Get-Command py -ErrorAction SilentlyContinue).Source
    if (-not $Python) {
        throw 'Python launcher (py) or .venv-person1 was not found. Install Python 3.11 first.'
    }
    Write-Host 'Using Python launcher with Python 3.11.'
}

Push-Location $ProjectRoot
try {
    if ($Python -eq $VenvPython) {
        & $Python -m pytest -q
        if ($LASTEXITCODE -ne 0) { throw 'Package 1 tests failed.' }
        & $Python -m person1_app --help | Out-Host
        if ($LASTEXITCODE -ne 0) { throw 'Package 1 command-line check failed.' }
    } else {
        & $Python -3.11 -m pytest -q
        if ($LASTEXITCODE -ne 0) { throw 'Package 1 tests failed.' }
        & $Python -3.11 -m person1_app --help | Out-Host
        if ($LASTEXITCODE -ne 0) { throw 'Package 1 command-line check failed.' }
    }
    Write-Host 'Package 1 verification completed successfully.' -ForegroundColor Green
} finally {
    Pop-Location
}
