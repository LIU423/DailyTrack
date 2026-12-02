<#
.SYNOPSIS
Run a single DailyTrack Notion sync (pull Inbox -> publish tables & dashboard -> optional local HTML).

.DESCRIPTION
Designed for both manual execution and silent Windows Task Scheduler catch-up after logon or wake.
Reads NOTION_TOKEN from the current user environment and never logs tokens or private text.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$ConfigPath,

    [string]$DataDir = $env:LIFE_OS_DATA_DIR,

    [string]$PythonPath = 'python',

    [string]$HtmlDir = '',

    [string]$LogFile = '',

    [switch]$DryRun
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)

$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$resolvedConfig = (Resolve-Path -LiteralPath $ConfigPath).Path

if (-not $DataDir) {
    throw 'Set -DataDir or LIFE_OS_DATA_DIR to the local DailyTrack data directory outside the repository.'
}
if (-not (Test-Path -LiteralPath $DataDir -PathType Container)) {
    throw "Data directory does not exist: $DataDir"
}
if (-not $env:NOTION_TOKEN) {
    throw 'NOTION_TOKEN is not set in the current environment.'
}

$previousDataDir = $env:LIFE_OS_DATA_DIR
$env:LIFE_OS_DATA_DIR = (Resolve-Path -LiteralPath $DataDir).Path

function Write-SyncLog {
    param([hashtable]$Entry)
    if (-not $LogFile) { return }
    $parent = Split-Path -Parent $LogFile
    if ($parent -and -not (Test-Path -LiteralPath $parent -PathType Container)) {
        New-Item -ItemType Directory -Path $parent -Force | Out-Null
    }
    $line = ($Entry | ConvertTo-Json -Compress -Depth 6)
    Add-Content -LiteralPath $LogFile -Value $line -Encoding utf8
}

$exitCode = 0
Push-Location $repoRoot
try {
    if ($DryRun) {
        $pullRaw = & $PythonPath -m life_os --json notion pull --config $resolvedConfig --dry-run
        $pullCode = $LASTEXITCODE
        $pushRaw = & $PythonPath -m life_os --json notion push --config $resolvedConfig --dry-run
        $pushCode = $LASTEXITCODE
        $exitCode = if ($pullCode -ne 0) { $pullCode } else { $pushCode }
        $summary = @{
            mode = 'dry_run'
            at = [DateTimeOffset]::UtcNow.ToString('o')
            exit_code = $exitCode
            pull_exit = $pullCode
            push_exit = $pushCode
        }
        Write-SyncLog $summary
        Write-Output $pullRaw
        Write-Output $pushRaw
        exit $exitCode
    }

    $cliArgs = @('-m', 'life_os', '--json', 'notion', 'sync', '--config', $resolvedConfig)
    $reportPath = $null
    if ($HtmlDir) {
        if (-not (Test-Path -LiteralPath $HtmlDir -PathType Container)) {
            throw "HTML output directory does not exist: $HtmlDir"
        }
        $stamp = (Get-Date).ToString('yyyyMMdd-HHmmss-fff')
        $reportPath = Join-Path (Resolve-Path -LiteralPath $HtmlDir).Path "dailytrack-$stamp.html"
        $cliArgs += @('--html', $reportPath)
    }

    $output = & $PythonPath @cliArgs
    $exitCode = $LASTEXITCODE

    $parsed = $null
    try {
        $parsed = ($output -join "`n") | ConvertFrom-Json
    } catch {
        $parsed = $null
    }

    $logEntry = @{
        mode = 'sync'
        at = [DateTimeOffset]::UtcNow.ToString('o')
        exit_code = $exitCode
        status = if ($parsed) { $parsed.status } else { 'unparsed' }
        complete = if ($parsed -and $parsed.PSObject.Properties['result'] -and $parsed.result) {
            [bool]$parsed.result.complete
        } else { $false }
        pulled = if ($parsed -and $parsed.PSObject.Properties['result'] -and $parsed.result -and $parsed.result.pull -and $parsed.result.pull.rows) {
            @($parsed.result.pull.rows).Count
        } else { 0 }
        dashboard = if ($parsed -and $parsed.PSObject.Properties['result'] -and $parsed.result -and $parsed.result.push) {
            $parsed.result.push.dashboard_status
        } else { $null }
        html_written = [bool]($reportPath -and (Test-Path -LiteralPath $reportPath -PathType Leaf))
    }
    Write-SyncLog $logEntry
    Write-Output ($output -join "`n")
    exit $exitCode
}
finally {
    Pop-Location
    if ($null -eq $previousDataDir) {
        Remove-Item Env:LIFE_OS_DATA_DIR -ErrorAction SilentlyContinue
    } else {
        $env:LIFE_OS_DATA_DIR = $previousDataDir
    }
}
