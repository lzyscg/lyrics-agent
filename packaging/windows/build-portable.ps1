[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidatePattern('^[0-9A-Za-z][0-9A-Za-z._-]*$')]
    [string]$ReleaseVersion
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Assert-WindowsX64 {
    if ($env:OS -ne 'Windows_NT' -or -not [Environment]::Is64BitOperatingSystem -or -not [Environment]::Is64BitProcess) {
        throw 'This builder must run on Windows x64.'
    }
}

function Assert-Sha256([string]$Value, [string]$Name) {
    if ($Value -notmatch '^[0-9a-f]{64}$' -or $Value -match '(?i)^(0+|f+)$') {
        throw "Lock entry $Name has a missing or marker SHA-256. Run update-runtime-lock.ps1 on Windows first."
    }
}

function Get-VerifiedDownload([object]$Item, [string]$Name, [string]$CacheDirectory, [string]$UrlProperty = 'url') {
    $expected = [string]$Item.sha256
    Assert-Sha256 $expected $Name
    $url = [string]$Item.$UrlProperty
    if (-not $url.StartsWith('https://')) { throw "Lock entry $Name must use HTTPS." }
    $filename = [System.IO.Path]::GetFileName(([uri]$url).AbsolutePath)
    if (-not $filename) { $filename = "$Name.download" }
    $target = Join-Path $CacheDirectory $filename
    if (-not (Test-Path -LiteralPath $target) -or (Get-FileHash -LiteralPath $target -Algorithm SHA256).Hash.ToLowerInvariant() -ne $expected) {
        Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $target
    }
    if ((Get-FileHash -LiteralPath $target -Algorithm SHA256).Hash.ToLowerInvariant() -ne $expected) {
        throw "SHA-256 verification failed for $Name."
    }
    return $target
}

function Copy-Tracked([string]$RepositoryRoot, [string]$Destination) {
    $patterns = @('app/**', 'launcher/**', 'templates/**', 'static/**', 'profiles/**', 'skills/**', 'fixtures/**', 'config/runtime.env.example', '*.cmd')
    $tracked = & git -C $RepositoryRoot ls-files -- @patterns
    if ($LASTEXITCODE -ne 0 -or -not $tracked) { throw 'Unable to enumerate tracked portable application files.' }
    foreach ($relative in $tracked) {
        if ($relative -match '(^|/)(\.git|\.venv|runtime|reports|output)(/|$)' -or $relative -match '(?i)(screenshot|playwright)') {
            continue
        }
        $source = Join-Path $RepositoryRoot $relative
        $target = Join-Path $Destination $relative
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $target) | Out-Null
        Copy-Item -LiteralPath $source -Destination $target -Force
    }
    foreach ($required in @('app/server.py', 'launcher/windows_launcher.py', 'static/index.html', 'templates/mountain-song/template.json')) {
        if (-not (Test-Path -LiteralPath (Join-Path $Destination $required))) { throw "Required tracked file missing: $required" }
    }
}

function Write-Manifest([string]$PackageRoot, [string]$Commit, [string]$Version) {
    $files = Get-ChildItem -LiteralPath $PackageRoot -File -Recurse |
        Where-Object { $_.FullName -ne (Join-Path $PackageRoot 'RELEASE-MANIFEST.json') } |
        Sort-Object { $_.FullName } |
        ForEach-Object {
            $relative = $_.FullName.Substring($PackageRoot.Length).TrimStart('\', '/') -replace '\\', '/'
            [ordered]@{ path = $relative; sha256 = (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash.ToLowerInvariant() }
        }
    $manifest = [ordered]@{
        schema_version = 'pi-song-portable-release-v1'
        release_version = $Version
        git_commit = $Commit
        files = @($files)
    }
    $json = $manifest | ConvertTo-Json -Depth 6
    [System.IO.File]::WriteAllText((Join-Path $PackageRoot 'RELEASE-MANIFEST.json'), $json + [Environment]::NewLine, [System.Text.UTF8Encoding]::new($false))
}

Assert-WindowsX64
$repositoryRoot = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$dirty = & git -C $repositoryRoot status --porcelain --untracked-files=no
if ($LASTEXITCODE -ne 0 -or $dirty) { throw 'Tracked worktree changes are not allowed for a release build.' }
$commit = (& git -C $repositoryRoot rev-parse HEAD).Trim()
if ($commit -notmatch '^[0-9a-f]{40}$') { throw 'A full tracked Git commit is required.' }

$lockPath = Join-Path $PSScriptRoot 'versions.lock.json'
$lock = Get-Content -LiteralPath $lockPath -Raw | ConvertFrom-Json
if ($lock.schema_version -ne 'pi-song-windows-runtime-lock-v1') { throw 'Unsupported runtime lock schema.' }
foreach ($name in @('python', 'node', 'portable_git', 'pip_bootstrap')) { Assert-Sha256 ([string]$lock.$name.sha256) $name }
Assert-Sha256 ([string]$lock.pi.sha256) 'pi'
if ($lock.pi.version -ne '0.81.1' -or $lock.pi.integrity -ne 'sha512-r6ovAsZOgAqbC/aU6s+/dPnv/sGZBuWyZNvi3pXjpbuX5wvp3XvGkQI7/VLvX2o9XpmpFaPUxKNym1WfkN/P8A==') {
    throw 'Pi lock version or integrity is not approved.'
}
Assert-Sha256 ([string]$lock.pi.package_lock_sha256) 'pi.package_lock'

$cache = Join-Path $PSScriptRoot '.cache'
$dist = Join-Path $repositoryRoot 'dist'
$staging = Join-Path $dist (".portable-" + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Force -Path $cache, $dist | Out-Null
try {
    $pythonZip = Get-VerifiedDownload $lock.python 'python' $cache
    $nodeZip = Get-VerifiedDownload $lock.node 'node' $cache
    $gitSfx = Get-VerifiedDownload $lock.portable_git 'portable_git' $cache
    $pipWheel = Get-VerifiedDownload $lock.pip_bootstrap 'pip_bootstrap' $cache
    $piTarball = Get-VerifiedDownload $lock.pi 'pi' $cache 'tarball'

    $packageRoot = Join-Path $staging 'Pi歌词生产台-Windows-x64'
    $runtime = Join-Path $packageRoot 'runtime'
    New-Item -ItemType Directory -Force -Path $packageRoot, $runtime | Out-Null
    Copy-Tracked $repositoryRoot $packageRoot

    $runtimeEnv = "PI_PROVIDER=opencode`nPI_MODEL=deepseek-v4-flash`nPI_API_KEY=`n"
    [System.IO.File]::WriteAllText((Join-Path $packageRoot 'config/runtime.env'), $runtimeEnv, [System.Text.UTF8Encoding]::new($false))

    $pythonRoot = Join-Path $runtime 'python'
    Expand-Archive -LiteralPath $pythonZip -DestinationPath $pythonRoot -Force
    $pth = Get-ChildItem -LiteralPath $pythonRoot -Filter 'python*._pth' | Select-Object -First 1
    if ($null -eq $pth) { throw 'Embedded Python ._pth file is missing.' }
    "python312.zip`n.`nLib/site-packages`nimport site`n" | Set-Content -LiteralPath $pth.FullName -Encoding ascii

    $nodeRoot = Join-Path $runtime 'node'
    $nodeExpanded = Join-Path $staging 'node-expanded'
    Expand-Archive -LiteralPath $nodeZip -DestinationPath $nodeExpanded -Force
    $nodeSource = Get-ChildItem -LiteralPath $nodeExpanded -Directory | Select-Object -First 1
    if ($null -eq $nodeSource) { throw 'Node archive has no runtime directory.' }
    New-Item -ItemType Directory -Force -Path $nodeRoot | Out-Null
    Copy-Item -Path (Join-Path $nodeSource.FullName '*') -Destination $nodeRoot -Recurse -Force

    $gitRoot = Join-Path $runtime 'git'
    $gitProcess = Start-Process -FilePath $gitSfx -ArgumentList @('-y', ("-o`"$gitRoot`"")) -Wait -PassThru -NoNewWindow
    if ($gitProcess.ExitCode -ne 0 -or -not (Test-Path -LiteralPath (Join-Path $gitRoot 'bin/bash.exe'))) { throw 'PortableGit extraction failed.' }

    $privateSite = Join-Path $pythonRoot 'Lib/site-packages'
    New-Item -ItemType Directory -Force -Path $privateSite | Out-Null
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [System.IO.Compression.ZipFile]::ExtractToDirectory($pipWheel, $privateSite)
    $wheelRoot = Join-Path $staging 'wheels'
    New-Item -ItemType Directory -Force -Path $wheelRoot | Out-Null
    $python = Join-Path $pythonRoot 'python.exe'
    & $python -m pip download --dest $wheelRoot --only-binary=:all: --require-hashes -r (Join-Path $PSScriptRoot 'python-requirements.lock.txt') | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Locked Python wheel download failed.' }
    & $python -m pip install --no-index --find-links $wheelRoot --only-binary=:all: --require-hashes --target $privateSite -r (Join-Path $PSScriptRoot 'python-requirements.lock.txt') | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Locked Python wheel installation failed.' }

    $piRoot = Join-Path $runtime 'pi'
    New-Item -ItemType Directory -Force -Path $piRoot | Out-Null
    $piPackageJson = @{ name = 'pi-portable-runtime'; version = '0.0.0'; private = $true; dependencies = @{ '@earendil-works/pi-coding-agent' = '0.81.1' } } |
        ConvertTo-Json -Depth 5
    [System.IO.File]::WriteAllText((Join-Path $piRoot 'package.json'), $piPackageJson + [Environment]::NewLine, [System.Text.UTF8Encoding]::new($false))
    $npm = Join-Path $nodeRoot 'npm.cmd'
    & $npm install --package-lock-only --ignore-scripts --no-audit --no-fund --prefix $piRoot | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Pi dependency lock resolution failed.' }
    $piPackageLockPath = Join-Path $piRoot 'package-lock.json'
    if ((Get-FileHash -LiteralPath $piPackageLockPath -Algorithm SHA256).Hash.ToLowerInvariant() -ne $lock.pi.package_lock_sha256) {
        throw 'Pi transitive dependency lock drifted; run update-runtime-lock.ps1 and review the change.'
    }
    $piPackageLock = Get-Content -LiteralPath $piPackageLockPath -Raw | ConvertFrom-Json
    $piPackageEntry = $piPackageLock.packages.PSObject.Properties['node_modules/@earendil-works/pi-coding-agent']
    if ($null -eq $piPackageEntry -or [string]$piPackageEntry.Value.integrity -ne [string]$lock.pi.integrity) {
        throw 'Pi package-lock integrity does not match the approved lock.'
    }

    # Put the already SHA-256-verified Pi tarball into the private npm cache.
    # npm ci below is offline, so the approved package-lock integrity must match
    # this cached content; it cannot substitute a registry download at install.
    $npmCache = Join-Path $staging 'npm-cache'
    New-Item -ItemType Directory -Force -Path $npmCache | Out-Null
    & $npm cache add $piTarball --cache $npmCache | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Unable to cache verified Pi tarball.' }
    foreach ($property in $piPackageLock.packages.PSObject.Properties) {
        $entry = $property.Value
        $resolved = $entry.PSObject.Properties['resolved']
        $integrity = $entry.PSObject.Properties['integrity']
        if ($null -eq $resolved -or $null -eq $integrity -or -not ([string]$resolved.Value).StartsWith('https://')) { continue }
        if ([string]$integrity.Value -eq [string]$lock.pi.integrity) { continue }
        & $npm cache add ([string]$resolved.Value) --cache $npmCache | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "Unable to cache locked npm dependency $($property.Name)." }
    }
    & $npm ci --offline --ignore-scripts --no-audit --no-fund --cache $npmCache --prefix $piRoot | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Locked offline Pi installation failed.' }
    if (-not (Test-Path -LiteralPath (Join-Path $piRoot 'node_modules/.bin/pi.cmd'))) { throw 'Pi executable is missing after install.' }

    Remove-Item -LiteralPath $wheelRoot, $nodeExpanded, $npmCache -Recurse -Force
    Write-Manifest $packageRoot $commit $ReleaseVersion
    $shortCommit = $commit.Substring(0, 7)
    $archive = Join-Path $dist ("Pi歌词生产台-Windows-x64-内部试用版-$ReleaseVersion-$shortCommit-base.zip")
    if (Test-Path -LiteralPath $archive) { Remove-Item -LiteralPath $archive -Force }
    Compress-Archive -LiteralPath $packageRoot -DestinationPath $archive -CompressionLevel Optimal
    $archiveHash = (Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash.ToLowerInvariant()
    $size = (Get-Item -LiteralPath $archive).Length
    Write-Output "path=$archive"
    Write-Output "size=$size"
    Write-Output "commit=$commit"
    Write-Output "sha256=$archiveHash"
} finally {
    Remove-Item -LiteralPath $staging -Recurse -Force -ErrorAction SilentlyContinue
}
