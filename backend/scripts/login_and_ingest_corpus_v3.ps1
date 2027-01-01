# Run in an interactive PowerShell window after DATABASE_URL is set to smartcampus-test.
# Python verifies the full libpq target and binds the login route to that connection.
$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')

if (-not $env:DATABASE_URL) { throw 'DATABASE_URL must be set to smartcampus-test.' }
& (Join-Path (Get-Location).Path '.venv\Scripts\python.exe') -c 'import os; from scripts.corpus_target import validate_target_url; validate_target_url(os.environ["DATABASE_URL"], "test")'
if ($LASTEXITCODE -ne 0) { throw 'Refusing an unsafe or non-test Neon endpoint.' }

$env:UV_CACHE_DIR = Join-Path (Split-Path (Split-Path (Get-Location).Path -Parent) -Parent) '.uv-cache'
$email = Read-Host 'Administrator email'
$securePassword = Read-Host 'Administrator password' -AsSecureString
$passwordPointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($securePassword)
try {
    $env:CORPUS_ADMIN_EMAIL = $email
    $env:CORPUS_ADMIN_PASSWORD = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($passwordPointer)
    & (Join-Path (Get-Location).Path '.venv\Scripts\python.exe') -m scripts.login_and_ingest_corpus_v3
    if ($LASTEXITCODE -ne 0) { throw 'Verified login or ingestion failed.' }
}
finally {
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($passwordPointer)
    Remove-Item Env:\CORPUS_ADMIN_EMAIL,Env:\CORPUS_ADMIN_PASSWORD -ErrorAction SilentlyContinue
    Remove-Variable securePassword -ErrorAction SilentlyContinue
}
