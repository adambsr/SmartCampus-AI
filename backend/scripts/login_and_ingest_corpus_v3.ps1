# Run in an interactive PowerShell window after DATABASE_URL is set to smartcampus-test.
# The administrator password and short-lived token stay in this process.
$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')

if (-not $env:DATABASE_URL) { throw 'DATABASE_URL must be set to smartcampus-test.' }
$target = [uri]$env:DATABASE_URL
if ($target.Host -notin @(
    'ep-royal-cherry-bgk0edh9.c-9.eu-central-1.aws.neon.tech',
    'ep-royal-cherry-bgk0edh9-pooler.c-9.eu-central-1.aws.neon.tech'
) -or $target.AbsolutePath -ne '/neondb') {
    throw 'Refusing a non-test Neon endpoint.'
}

$env:UV_CACHE_DIR = Join-Path (Split-Path (Split-Path (Get-Location).Path -Parent) -Parent) '.uv-cache'
$email = Read-Host 'Administrator email'
$securePassword = Read-Host 'Administrator password' -AsSecureString
$passwordPointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($securePassword)
try {
    $password = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($passwordPointer)
    $body = @{ email = $email; password = $password } | ConvertTo-Json -Compress
    $response = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/v1/auth/login' -Method Post -ContentType 'application/json' -Body $body -TimeoutSec 30
    $password = $null
    $body = $null
    if ($response.user.role -ne 'admin' -or -not $response.access_token) {
        throw 'An active administrator account is required.'
    }
    $env:CORPUS_ADMIN_TOKEN = $response.access_token
    $response = $null
    Write-Host 'Administrator login accepted. Checking the corpus and test database.'
    & uv run --offline --locked python -m scripts.ingest_corpus_v3
    if ($LASTEXITCODE -ne 0) { throw 'Ingestion dry run failed; no upload attempted.' }
    & uv run --offline --locked python -m scripts.ingest_corpus_v3 --apply
    if ($LASTEXITCODE -ne 0) { throw 'Upload failed; inspect output before retrying.' }
    & uv run --offline --locked python -m scripts.ingest_corpus_v3
    if ($LASTEXITCODE -ne 0) { throw 'Post-upload verification failed.' }
    Write-Host 'Test corpus staging complete. No documents were published or indexed.'
}
finally {
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($passwordPointer)
    Remove-Item Env:\CORPUS_ADMIN_TOKEN -ErrorAction SilentlyContinue
    Remove-Variable password, body, response, securePassword -ErrorAction SilentlyContinue
}
