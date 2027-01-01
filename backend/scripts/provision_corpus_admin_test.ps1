# Operator-only test branch bootstrap. DATABASE_URL must be set in this process.
# Generates a random password once, protects it with Windows DPAPI for this user,
# and passes it only to the existing account/login/upload services in memory.
$ErrorActionPreference = 'Stop'
$backend = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$workspace = Split-Path (Split-Path $backend -Parent) -Parent
Set-Location $backend

if (-not $env:DATABASE_URL) { throw 'DATABASE_URL must be set to smartcampus-test.' }
$target = [uri]$env:DATABASE_URL
if ($target.Host -notin @(
    'ep-royal-cherry-bgk0edh9.c-9.eu-central-1.aws.neon.tech',
    'ep-royal-cherry-bgk0edh9-pooler.c-9.eu-central-1.aws.neon.tech'
) -or $target.AbsolutePath -ne '/neondb') {
    throw 'Refusing a non-test Neon endpoint.'
}

$secretDir = Join-Path $workspace '.credentials'
$secretFile = Join-Path $secretDir 'corpus-admin-test.dpapi'
New-Item -ItemType Directory -Path $secretDir -Force | Out-Null
$securePassword = $null
if (Test-Path -LiteralPath $secretFile) {
    $securePassword = (Get-Content -LiteralPath $secretFile -Raw).Trim() | ConvertTo-SecureString
} else {
    $bytes = New-Object byte[] 32
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    $generated = [Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+','-').Replace('/','_')
    $securePassword = ConvertTo-SecureString -String $generated -AsPlainText -Force
    $securePassword | ConvertFrom-SecureString | Set-Content -LiteralPath $secretFile -Encoding ASCII
    $generated = $null
    [Array]::Clear($bytes, 0, $bytes.Length)
}

$pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($securePassword)
try {
    $env:CORPUS_ADMIN_PASSWORD = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer)
    & (Join-Path $backend '.venv\Scripts\python.exe') -m scripts.provision_and_ingest_corpus_v3
    if ($LASTEXITCODE -ne 0) { throw 'Provisioning or ingestion failed; inspect the non-secret output.' }
    Write-Output "Dedicated credential is DPAPI-protected for this Windows user at $secretFile"
}
finally {
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer)
    Remove-Item Env:\CORPUS_ADMIN_PASSWORD -ErrorAction SilentlyContinue
    Remove-Variable securePassword -ErrorAction SilentlyContinue
}
