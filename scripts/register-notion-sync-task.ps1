<#
.SYNOPSIS
Register, preview, or remove a silent Windows Scheduled Task for DailyTrack Notion sync.

.DESCRIPTION
Configures a single-instance (IgnoreNew) background task running scripts/notion-sync.ps1
at user logon, on wake from sleep (Power-Troubleshooter Event ID 1), and optionally on a
repeating interval. Uses -Preview to inspect the exact configuration without modifying Windows.
#>
[CmdletBinding(DefaultParameterSetName = 'Register')]
param(
    [string]$TaskName = 'DailyTrack-Notion-Sync',

    [Parameter(ParameterSetName = 'Register', Mandatory = $true)]
    [string]$ConfigPath,

    [Parameter(ParameterSetName = 'Register', Mandatory = $true)]
    [string]$DataDir,

    [Parameter(ParameterSetName = 'Register', Mandatory = $true)]
    [string]$PythonPath,

    [Parameter(ParameterSetName = 'Register')]
    [string]$HtmlDir = '',

    [Parameter(ParameterSetName = 'Register')]
    [string]$LogFile = '',

    [Parameter(ParameterSetName = 'Register')]
    [ValidateRange(0, 1440)]
    [int]$IntervalMinutes = 0,

    [Parameter(ParameterSetName = 'Register')]
    [switch]$Preview,

    [Parameter(ParameterSetName = 'Unregister', Mandatory = $true)]
    [switch]$Unregister
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

if ($Unregister) {
    if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
        Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
        Write-Output "Removed scheduled task: $TaskName"
    } else {
        Write-Output "Scheduled task not found: $TaskName"
    }
    exit 0
}

$syncScript = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot 'notion-sync.ps1')).Path
$launcher = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot 'launch-notion-sync.py')).Path
$resolvedConfig = (Resolve-Path -LiteralPath $ConfigPath).Path
$resolvedData = (Resolve-Path -LiteralPath $DataDir).Path
$resolvedPython = (Resolve-Path -LiteralPath $PythonPath).Path
$pythonw = Join-Path (Split-Path -Parent $resolvedPython) 'pythonw.exe'
if (-not (Test-Path -LiteralPath $pythonw -PathType Leaf)) {
    throw 'The environment selected by -PythonPath must include pythonw.exe for background sync.'
}

function Quote-Arg {
    param([string]$Value)
    return '"' + ($Value -replace '"', '\"') + '"'
}

$argParts = @(
    (Quote-Arg $launcher),
    '-NoProfile',
    '-NonInteractive',
    '-ExecutionPolicy', 'Bypass',
    '-File', (Quote-Arg $syncScript),
    '-ConfigPath', (Quote-Arg $resolvedConfig),
    '-DataDir', (Quote-Arg $resolvedData),
    '-PythonPath', (Quote-Arg $resolvedPython)
)
if ($HtmlDir) {
    $resolvedHtml = (Resolve-Path -LiteralPath $HtmlDir).Path
    $argParts += @('-HtmlDir', (Quote-Arg $resolvedHtml))
}
if ($LogFile) {
    $argParts += @('-LogFile', (Quote-Arg $LogFile))
}
$argumentString = $argParts -join ' '

$triggerDescriptions = @(
    "At logon for $env:USERNAME (delay PT30S)",
    'On System event Microsoft-Windows-Power-Troubleshooter EventID 1 (wake from sleep, delay PT20S)'
)
if ($IntervalMinutes -gt 0) {
    $triggerDescriptions += "Repeat every $IntervalMinutes minutes"
}

if ($Preview) {
    [pscustomobject]@{
        task_name = $TaskName
        execute = $pythonw
        arguments = $argumentString
        triggers = $triggerDescriptions
        multiple_instances = 'IgnoreNew'
        network_required = $true
        run_on_batteries = $true
    } | ConvertTo-Json -Depth 5
    exit 0
}

$action = New-ScheduledTaskAction -Execute $pythonw -Argument $argumentString

$logonTrigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$logonTrigger.Delay = 'PT30S'

$eventTriggerClass = Get-CimClass -ClassName MSFT_TaskEventTrigger -Namespace Root/Microsoft/Windows/TaskScheduler
$wakeTrigger = New-CimInstance -CimClass $eventTriggerClass -ClientOnly
$wakeTrigger.Enabled = $true
$wakeTrigger.Delay = 'PT20S'
$wakeTrigger.Subscription = "<QueryList><Query Id='0' Path='System'><Select Path='System'>*[System[Provider[@Name='Microsoft-Windows-Power-Troubleshooter'] and EventID=1]]</Select></Query></QueryList>"

$triggers = @($logonTrigger, $wakeTrigger)
if ($IntervalMinutes -gt 0) {
    # Updating a task action can cancel an active repetition of an event trigger.
    $interval = New-TimeSpan -Minutes $IntervalMinutes
    $triggers += New-ScheduledTaskTrigger -Once -At ((Get-Date) + $interval) -RepetitionInterval $interval
}

$settings = New-ScheduledTaskSettingsSet `
    -MultipleInstances IgnoreNew `
    -StartWhenAvailable `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -RunOnlyIfNetworkAvailable `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 10)

$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $action `
    -Trigger $triggers `
    -Settings $settings `
    -Principal $principal `
    -Description 'DailyTrack silent Notion Inbox catch-up and dashboard projection sync.' `
    -Force | Out-Null

Write-Output "Registered scheduled task: $TaskName"
