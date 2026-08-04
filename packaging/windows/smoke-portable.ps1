[CmdletBinding(DefaultParameterSetName = 'NoProvider')]
param(
    [Parameter(Mandatory = $true)]
    [string]$PackageRoot,
    [Parameter(Mandatory = $true, ParameterSetName = 'NoProvider')]
    [switch]$NoProvider,
    [Parameter(Mandatory = $true, ParameterSetName = 'Provider')]
    [switch]$Provider,
    [string]$EvidencePath,
    [ValidateRange(30, 900)]
    [int]$CaseTimeoutSeconds = 360
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Assert-That([bool]$Condition, [string]$Message) {
    if (-not $Condition) { throw $Message }
}

function Invoke-Portable([string[]]$Arguments, [switch]$AllowFailure) {
    $output = & $script:PortablePython $script:Launcher @Arguments 2>&1
    $exitCode = $LASTEXITCODE
    if (-not $AllowFailure -and $exitCode -ne 0) {
        throw "Portable launcher failed: $($output -join [Environment]::NewLine)"
    }
    return [pscustomobject]@{ ExitCode = $exitCode; Output = @($output | ForEach-Object { "$($_)" }) }
}

function Invoke-Json([string]$Method, [string]$Path, [object]$Body = $null) {
    $uri = "http://127.0.0.1:8791$Path"
    if ($null -eq $Body) {
        return Invoke-RestMethod -Method $Method -Uri $uri -TimeoutSec 20
    }
    return Invoke-RestMethod -Method $Method -Uri $uri -TimeoutSec 20 -ContentType 'application/json; charset=utf-8' -Body ($Body | ConvertTo-Json -Depth 12 -Compress)
}

function Get-Health() {
    return Invoke-Json 'GET' '/api/health'
}

function Stop-Portable() {
    $record = Join-Path $script:RunRoot 'PiSwimlaneLite/run/instance.json'
    if (-not (Test-Path -LiteralPath $record)) { return }
    $result = Invoke-Portable @('stop') -AllowFailure
    if ($result.ExitCode -ne 0 -or -not ($result.Output -join "`n") -match '^(stopped|not_running)$') {
        throw "Portable safe stop failed: $($result.Output -join [Environment]::NewLine)"
    }
}

function Redacted-AttemptEvidence([int]$Attempt, [object]$State) {
    $sessions = @()
    if ($State.session_ids -is [System.Collections.IDictionary]) {
        $sessions = @($State.session_ids.Keys | Sort-Object | ForEach-Object {
            [ordered]@{ role = [string]$_; session_id = [string]$State.session_ids[$_] }
        })
    } elseif ($null -ne $State.session_ids) {
        $sessions = @($State.session_ids.PSObject.Properties | Sort-Object Name | ForEach-Object {
            [ordered]@{ role = [string]$_.Name; session_id = [string]$_.Value }
        })
    }
    return [ordered]@{
        attempt = $Attempt
        case_id = [string]$State.case_id
        status = [string]$State.status
        phase = [string]$State.phase
        turn_count = [int]$State.turn_count
        session_ids = $sessions
        hard_gate_pass = if ($null -ne $State.hard_validation) { [bool]$State.hard_validation.pass } else { $null }
        template_gate_pass = if ($null -ne $State.template_gate) { [bool]$State.template_gate.pass } else { $null }
        blocking_code = if ($null -ne $State.blocking) { [string]$State.blocking.code } else { $null }
    }
}

function Wait-For-TerminalCase([string]$CaseId) {
    $deadline = [DateTime]::UtcNow.AddSeconds($CaseTimeoutSeconds)
    do {
        $state = Invoke-Json 'GET' "/api/cases/$CaseId"
        if (@('delivered', 'failed', 'cancelled', 'waiting_human', 'quarantined') -contains [string]$state.status) {
            return $state
        }
        Start-Sleep -Seconds 2
    } while ([DateTime]::UtcNow -lt $deadline)
    return Invoke-Json 'GET' "/api/cases/$CaseId"
}

function Cancel-NonterminalCase([string]$CaseId) {
    try {
        $state = Invoke-Json 'GET' "/api/cases/$CaseId"
        if (@('created', 'running', 'waiting_human') -contains [string]$state.status) {
            # Cancellation uses the public API, which records an honest terminal
            # transition. This smoke never edits a Case file or journal.
            Invoke-Json 'POST' "/api/cases/$CaseId/cancel" | Out-Null
        }
    } catch {
        Write-Verbose "Case cleanup could not inspect $CaseId: $($_.Exception.Message)"
    }
}

$script:Evidence = [ordered]@{
    schema_version = 'windows-portable-smoke-v1'
    mode = if ($Provider) { 'real_provider' } else { 'no_provider' }
    platform = [Environment]::OSVersion.VersionString
    architecture = [Environment]::Is64BitOperatingSystem
    attempts = @()
}
$script:CreatedCases = [System.Collections.Generic.List[string]]::new()
$script:OriginalPath = $env:PATH
$script:OriginalLocalAppData = $env:LOCALAPPDATA
$script:RunRoot = $null
$script:CleanupError = $null

try {
    Assert-That ($env:OS -eq 'Windows_NT' -and [Environment]::Is64BitOperatingSystem -and [Environment]::Is64BitProcess) 'Portable smoke requires Windows x64.'
    $root = (Resolve-Path -LiteralPath $PackageRoot).Path
    $script:PortablePython = Join-Path $root 'runtime/python/python.exe'
    $script:Launcher = Join-Path $root 'launcher/windows_launcher.py'
    $runtimeEnv = Join-Path $root 'config/runtime.env'
    $manifestPath = Join-Path $root 'RELEASE-MANIFEST.json'
    foreach ($required in @($script:PortablePython, $script:Launcher, $runtimeEnv, $manifestPath, (Join-Path $root 'runtime/node/node.exe'), (Join-Path $root 'runtime/git/bin/git.exe'), (Join-Path $root 'runtime/pi/node_modules/.bin/pi.cmd'))) {
        Assert-That (Test-Path -LiteralPath $required) "Portable runtime member is missing: $required"
    }

    # Keep Windows system folders, but remove all installed Python/Node/Git/Pi
    # entries. The launcher itself then sets the child PATH to bundled runtimes.
    $env:PATH = (($script:OriginalPath -split ';' | Where-Object {
        $_ -and $_ -notmatch '(?i)(^|[\\/])(python(?:\d+)?|node(?:js)?|git|pi)([\\/]|$)'
    }) -join ';')
    foreach ($command in @('python', 'python3', 'node', 'npm', 'git', 'pi')) {
        Assert-That ($null -eq (Get-Command $command -ErrorAction SilentlyContinue)) "System $command remained on PATH."
    }
    Remove-Item Env:OPENCODE_API_KEY -ErrorAction SilentlyContinue
    Remove-Item Env:PI_API_KEY -ErrorAction SilentlyContinue
    $script:RunRoot = Join-Path $env:TEMP ("PiSmoke-" + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $script:RunRoot -Force | Out-Null
    $env:LOCALAPPDATA = $script:RunRoot

    $manifest = Get-Content -LiteralPath $manifestPath -Raw | ConvertFrom-Json
    Assert-That ($manifest.schema_version -eq 'pi-song-portable-release-v1') 'Release manifest schema is invalid.'
    Assert-That ($manifest.git_commit -match '^[0-9a-f]{40}$') 'Release manifest does not include a full commit.'

    if ($NoProvider) {
        $envLines = Get-Content -LiteralPath $runtimeEnv
        Assert-That (@($envLines | Where-Object { $_ -eq 'PI_API_KEY=' }).Count -eq 1) 'No-provider package contains a configured Key.'
        $start = Invoke-Portable @('start') -AllowFailure
        Assert-That ($start.ExitCode -ne 0) 'No-provider archive unexpectedly started a provider runtime.'
        Assert-That (-not (Test-Path -LiteralPath (Join-Path $script:RunRoot 'PiSwimlaneLite/data'))) 'No-provider smoke wrote Case data.'
        $script:Evidence.no_provider_fail_closed = $true
        # The intentionally failing launcher is the last native command in
        # this branch. Clear its exit value so the smoke itself reports pass.
        $global:LASTEXITCODE = 0
        return
    }

    $firstStart = Invoke-Portable @('start')
    Assert-That (($firstStart.Output -join "`n") -match '^(started|reused)$') 'Portable launcher did not return a singleton start result.'
    $health = Get-Health
    Assert-That ($health.ok -eq $true -and $health.app_id -eq 'pi-song-swimlane-lite') 'Health app identity is invalid.'
    Assert-That ($health.portable -eq $true) 'Health did not report portable mode.'
    Assert-That ($health.git_commit -eq $manifest.git_commit) 'Health commit does not match the release manifest.'
    Assert-That ($health.release_version -eq $manifest.release_version) 'Health release version does not match the release manifest.'
    Assert-That ([string]$health.instance_id -match '^[0-9a-f]{64}$') 'Health does not expose a valid singleton identity.'
    $models = Invoke-Json 'GET' '/api/models'
    Assert-That ($models.selection_locked -eq $true -and $models.portable_config.model_id -eq 'opencode/deepseek-v4-flash') 'Portable model is not locked to opencode/deepseek-v4-flash.'
    $templates = @(Invoke-Json 'GET' '/api/templates')
    $mountain = @($templates | Where-Object { $_.template_id -eq 'mountain-song' -and $_.default_version -eq 'v1' })
    Assert-That ($mountain.Count -eq 1) 'Active mountain-song/v1 template is unavailable.'
    $beforeIndex = @(Invoke-Json 'GET' '/api/cases')
    $secondStart = Invoke-Portable @('start')
    Assert-That (($secondStart.Output -join "`n") -match '^reused$') 'Second launch did not reuse the singleton process.'
    Stop-Portable
    $restart = Invoke-Portable @('start')
    Assert-That (($restart.Output -join "`n") -match '^started$') 'Portable restart did not start a verified new instance.'
    $afterRestartIndex = @(Invoke-Json 'GET' '/api/cases')
    Assert-That ($afterRestartIndex.Count -eq $beforeIndex.Count) 'Safe restart changed the Case index.'

    $fixturePath = Join-Path $root 'fixtures/template_acceptance/mountain-ph009.json'
    Assert-That (Test-Path -LiteralPath $fixturePath) 'Public smoke fixture is absent from the portable package.'
    $fixture = Get-Content -LiteralPath $fixturePath -Raw | ConvertFrom-Json
    for ($attempt = 1; $attempt -le 3; $attempt++) {
        $payload = [ordered]@{ template_id = 'mountain-song'; template_version = 'v1'; inputs = $fixture.inputs; max_repairs = [int]$fixture.max_repairs }
        $created = Invoke-Json 'POST' '/api/template-cases' $payload
        $caseId = [string]$created.case_id
        Assert-That ($caseId -match '^case-') 'Provider smoke did not create a fresh Case.'
        $script:CreatedCases.Add($caseId)
        $state = Wait-For-TerminalCase $caseId
        $script:Evidence.attempts += ,(Redacted-AttemptEvidence $attempt $state)
        if ([string]$state.status -eq 'delivered') { break }
    }
    $delivered = @($script:Evidence.attempts | Where-Object { $_.status -eq 'delivered' })
    Assert-That ($delivered.Count -ge 1) 'No fresh public-fixture Case reached delivered after three provider attempts.'
    $index = @(Invoke-Json 'GET' '/api/cases')
    foreach ($caseId in $script:CreatedCases) {
        Assert-That (@($index | Where-Object { $_.case_id -eq $caseId }).Count -eq 1) "Case index lost $caseId."
    }
    $script:Evidence.delivered_case_id = [string]$delivered[0].case_id
} finally {
    foreach ($caseId in $script:CreatedCases) { Cancel-NonterminalCase $caseId }
    try { Stop-Portable } catch { $script:CleanupError = $_ }
    if ($EvidencePath) {
        $target = [System.IO.Path]::GetFullPath($EvidencePath)
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $target) | Out-Null
        [System.IO.File]::WriteAllText($target, ($script:Evidence | ConvertTo-Json -Depth 8) + [Environment]::NewLine, [System.Text.UTF8Encoding]::new($false))
    }
    if ($script:RunRoot -and (Test-Path -LiteralPath $script:RunRoot)) {
        Remove-Item -LiteralPath $script:RunRoot -Recurse -Force -ErrorAction SilentlyContinue
    }
    $env:PATH = $script:OriginalPath
    if ($null -eq $script:OriginalLocalAppData) { Remove-Item Env:LOCALAPPDATA -ErrorAction SilentlyContinue } else { $env:LOCALAPPDATA = $script:OriginalLocalAppData }
    if ($null -ne $script:CleanupError) { throw $script:CleanupError }
}
