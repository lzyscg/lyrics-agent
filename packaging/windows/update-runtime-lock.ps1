[CmdletBinding()]
param(
    [string]$LockPath = (Join-Path $PSScriptRoot 'versions.lock.json')
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Get-Sha256([string]$Path) {
    return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
}

function Get-LockedDownload([string]$Name, [string]$Url, [string]$CacheDirectory) {
    $target = Join-Path $CacheDirectory ("$Name.download")
    Invoke-WebRequest -UseBasicParsing -Uri $Url -OutFile $target
    return $target
}

$resolvedLockPath = (Resolve-Path -LiteralPath $LockPath).Path
$lock = Get-Content -LiteralPath $resolvedLockPath -Raw | ConvertFrom-Json
if ($lock.schema_version -ne 'pi-song-windows-runtime-lock-v1') { throw 'Unsupported runtime lock schema.' }

$cache = Join-Path $PSScriptRoot '.cache'
New-Item -ItemType Directory -Force -Path $cache | Out-Null
foreach ($name in @('python', 'node', 'portable_git', 'pip_bootstrap')) {
    $item = $lock.$name
    if (-not $item.version -or -not $item.url) { throw "Lock entry $name is incomplete." }
    $item.sha256 = Get-Sha256 (Get-LockedDownload $name $item.url $cache)
}
if (-not $lock.pi.package -or -not $lock.pi.version -or -not $lock.pi.tarball -or -not $lock.pi.integrity) {
    throw 'Lock entry pi is incomplete.'
}
$lock.pi.sha256 = Get-Sha256 (Get-LockedDownload 'pi-coding-agent' $lock.pi.tarball $cache)

# The complete npm resolution is represented by this reproducibility fingerprint.
# A normal build recreates the package-lock and rejects any dependency drift.
$node = Get-Command npm -ErrorAction SilentlyContinue
if ($null -eq $node) { throw 'npm is required to refresh the Pi dependency lock fingerprint.' }
$temporary = Join-Path ([System.IO.Path]::GetTempPath()) ("pi-lock-" + [guid]::NewGuid().ToString('N'))
try {
    New-Item -ItemType Directory -Path $temporary | Out-Null
    $packageJson = @{ name = 'pi-portable-runtime'; version = '0.0.0'; private = $true; dependencies = @{} }
    $packageJson.dependencies[[string]$lock.pi.package] = [string]$lock.pi.version
    $packageJsonContent = $packageJson | ConvertTo-Json -Depth 5
    [System.IO.File]::WriteAllText((Join-Path $temporary 'package.json'), $packageJsonContent + [Environment]::NewLine, [System.Text.UTF8Encoding]::new($false))
    & $node.Source install --package-lock-only --ignore-scripts --no-audit --no-fund --prefix $temporary | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Unable to resolve Pi package lock.' }
    $lock.pi.package_lock_sha256 = Get-Sha256 (Join-Path $temporary 'package-lock.json')
} finally {
    Remove-Item -LiteralPath $temporary -Recurse -Force -ErrorAction SilentlyContinue
}

$json = $lock | ConvertTo-Json -Depth 8
[System.IO.File]::WriteAllText($resolvedLockPath, $json + [Environment]::NewLine, [System.Text.UTF8Encoding]::new($false))
Write-Output "Updated concrete SHA-256 values in $resolvedLockPath"
