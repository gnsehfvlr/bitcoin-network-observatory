param(
    [string]$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path,
    [switch]$VerifyOnly
)

$ErrorActionPreference = 'Stop'
$expectedRemote = 'https://github.com/gnsehfvlr/bitcoin-network-observatory.git'
$logPath = Join-Path $ProjectRoot 'data/push-scheduled.log'
New-Item -ItemType Directory -Path (Split-Path $logPath) -Force | Out-Null

function Write-Log([string]$message) {
    Add-Content -LiteralPath $logPath -Value "$(Get-Date -Format o) $message"
}

try {
    $remote = (& git -C $ProjectRoot remote get-url origin).Trim()
    if ($LASTEXITCODE -ne 0 -or $remote -ne $expectedRemote) { throw "Remote mismatch: $remote" }
    $branch = (& git -C $ProjectRoot branch --show-current).Trim()
    if ($LASTEXITCODE -ne 0 -or $branch -ne 'main') { throw "Expected main branch, found: $branch" }
    $changes = & git -C $ProjectRoot status --porcelain
    if ($LASTEXITCODE -ne 0 -or $changes) { throw 'Working tree is not clean' }
    $localHead = (& git -C $ProjectRoot rev-parse --verify HEAD).Trim()
    if ($LASTEXITCODE -ne 0 -or -not $localHead) { throw 'No local commit to push' }
    $env:GIT_TERMINAL_PROMPT = '0'
    if ($VerifyOnly) {
        & git -C $ProjectRoot -c credential.interactive=never ls-remote origin *> $null
        if ($LASTEXITCODE -ne 0) { throw 'Remote is unreachable' }
        Write-Log "Preflight passed for local HEAD $localHead; no push requested"
        exit 0
    }
    $previousErrorAction = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $output = & git -C $ProjectRoot -c credential.interactive=never push --set-upstream origin main 2>&1
        $code = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $previousErrorAction
    }
    foreach ($line in $output) { Write-Log "$line" }
    if ($code -ne 0) { throw "Git push failed with exit code $code" }
    $remoteHead = & git -C $ProjectRoot ls-remote origin refs/heads/main
    if ($LASTEXITCODE -ne 0 -or -not $remoteHead -or ($remoteHead -split '\s+')[0] -ne $localHead) {
        throw 'Remote main does not match local HEAD after push'
    }
    Write-Log "Push verified: remote main is $localHead"
    exit 0
} catch {
    Write-Log "Push not completed: $($_.Exception.Message)"
    exit 1
}
