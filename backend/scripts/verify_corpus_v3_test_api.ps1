# API verification through an in-process FastAPI app bound to the verified test DB.
$ErrorActionPreference = 'Stop'
$backend = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$workspace = Split-Path (Split-Path $backend -Parent) -Parent
$secretFile = Join-Path $workspace '.credentials\corpus-admin-test.dpapi'
if (-not (Test-Path -LiteralPath $secretFile)) { throw 'Dedicated encrypted test credential is missing.' }
if (-not $env:DATABASE_URL) { throw 'DATABASE_URL must be set to smartcampus-test.' }
Set-Location $backend
& (Join-Path $backend '.venv\Scripts\python.exe') -c 'import os; from scripts.corpus_target import validate_target_url; validate_target_url(os.environ["DATABASE_URL"], "test")'
if ($LASTEXITCODE -ne 0) { throw 'Refusing an unsafe or non-test Neon endpoint.' }
$secure = (Get-Content -LiteralPath $secretFile -Raw).Trim() | ConvertTo-SecureString
$pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
try {
    $env:CORPUS_ADMIN_PASSWORD = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer)
    & (Join-Path $backend '.venv\Scripts\python.exe') -m scripts.verify_corpus_v3_api
    if ($LASTEXITCODE -ne 0) { throw 'Verified admin API check failed.' }
}
finally {
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer)
    Remove-Item Env:\CORPUS_ADMIN_PASSWORD -ErrorAction SilentlyContinue
    Remove-Variable secure -ErrorAction SilentlyContinue
}
