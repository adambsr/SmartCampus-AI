# Read-only API verification using the dedicated DPAPI-protected test account.
$ErrorActionPreference = 'Stop'
$backend = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$workspace = Split-Path (Split-Path $backend -Parent) -Parent
$secretFile = Join-Path $workspace '.credentials\corpus-admin-test.dpapi'
$manifestPath = Join-Path $workspace 'Corpus-Rag-V3\02_controle_hors_index\manifest_documents.csv'
$download = Join-Path $workspace '.verify-corpus-download.docx'
if (-not (Test-Path -LiteralPath $secretFile)) { throw 'Dedicated encrypted test credential is missing.' }
if (-not $env:DATABASE_URL) { throw 'DATABASE_URL must be set to smartcampus-test.' }
$target = [uri]$env:DATABASE_URL
if ($target.Host -notin @(
    'ep-royal-cherry-bgk0edh9.c-9.eu-central-1.aws.neon.tech',
    'ep-royal-cherry-bgk0edh9-pooler.c-9.eu-central-1.aws.neon.tech'
) -or $target.AbsolutePath -ne '/neondb') { throw 'Refusing a non-test Neon endpoint.' }

$secure = (Get-Content -LiteralPath $secretFile -Raw).Trim() | ConvertTo-SecureString
$pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
try {
    $password = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer)
    $body = @{ email = 'corpus-admin@example.com'; password = $password } | ConvertTo-Json -Compress
    $auth = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/v1/auth/login' -Method Post -ContentType 'application/json' -Body $body
    $password = $null
    $body = $null
    if ($auth.user.email -ne 'corpus-admin@example.com' -or $auth.user.role -ne 'admin') {
        throw 'Dedicated admin authentication failed.'
    }
    $headers = @{ Authorization = "Bearer $($auth.access_token)" }
    $auth = $null
    $rows = Import-Csv -LiteralPath $manifestPath
    $inventory = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/v1/admin/documents?limit=100' -Headers $headers
    if ($inventory.total -ne 22 -or $rows.Count -ne 22) { throw 'Expected 22 documents in manifest and admin list.' }
    $checked = 0
    foreach ($item in $inventory.items) {
        $detail = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/admin/documents/$($item.id)" -Headers $headers
        $file = $detail.files | Where-Object { $_.version -eq $detail.version } | Select-Object -First 1
        $row = $rows | Where-Object { $_.filename -eq $file.original_name } | Select-Object -First 1
        if (-not $row -or $file.sha256 -ne $row.sha256 -or $detail.institution -ne $row.institution -or
            $detail.document_type -ne $row.document_type -or $detail.language -ne $row.language) {
            throw "Metadata mismatch for document $($item.id)."
        }
        $expectedStatus = if ($row.filename -like 'IIT_REG_*') { 'draft' } else { 'published' }
        if ($detail.publication_status -ne $expectedStatus) {
            throw "Publication state mismatch for document $($item.id)."
        }
        Invoke-WebRequest -Uri "http://127.0.0.1:8000/api/v1/admin/documents/$($item.id)/file" -Headers $headers -OutFile $download -UseBasicParsing
        $checksum = (Get-FileHash -LiteralPath $download -Algorithm SHA256).Hash.ToLowerInvariant()
        if ($checksum -ne $row.sha256) { throw "Downloaded binary mismatch for document $($item.id)." }
        Remove-Item -LiteralPath $download
        $checked++
    }
    Write-Output "Admin API verified: $checked documents and downloadable binaries, with matching metadata and SHA-256."
}
finally {
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer)
    Remove-Item -LiteralPath $download -ErrorAction SilentlyContinue
    Remove-Variable password,body,auth,headers,secure -ErrorAction SilentlyContinue
}
