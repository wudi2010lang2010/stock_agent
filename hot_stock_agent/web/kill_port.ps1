param(
    [Parameter(Mandatory = $true)]
    [int]$Port,

    [Parameter(Mandatory = $true)]
    [string]$Root
)

$ErrorActionPreference = "SilentlyContinue"
$normalizedRoot = [System.IO.Path]::GetFullPath($Root).TrimEnd("\")

function Get-ProcessInfoById {
    param([int]$ProcessId)
    Get-CimInstance Win32_Process -Filter "ProcessId=$ProcessId"
}

function Get-AncestorProcessIds {
    param([int]$ProcessId)

    $ids = New-Object System.Collections.Generic.HashSet[int]
    $current = Get-ProcessInfoById -ProcessId $ProcessId
    while ($null -ne $current -and $current.ParentProcessId) {
        if (-not $ids.Add([int]$current.ParentProcessId)) {
            break
        }
        $current = Get-ProcessInfoById -ProcessId ([int]$current.ParentProcessId)
    }
    return $ids
}

function Test-ProjectLauncher {
    param($ProcessInfo)

    if ($null -eq $ProcessInfo) {
        return $false
    }

    $cmd = [string]$ProcessInfo.CommandLine
    if ([string]::IsNullOrWhiteSpace($cmd)) {
        return $false
    }

    $cmdLower = $cmd.ToLowerInvariant()
    $rootLower = $normalizedRoot.ToLowerInvariant()
    if (-not $cmdLower.Contains($rootLower)) {
        return $false
    }

    return (
        $cmdLower.Contains("uvicorn") -or
        $cmdLower.Contains("vite") -or
        $cmdLower.Contains("npm run dev") -or
        $cmdLower.Contains("start_backend.bat") -or
        $cmdLower.Contains("start_frontend.bat") -or
        $cmdLower.Contains("hot_stock_agent.web.backend")
    )
}

$selfAncestors = Get-AncestorProcessIds -ProcessId $PID
$connections = @(
    Get-NetTCPConnection -LocalPort $Port -State Listen |
        Select-Object -ExpandProperty OwningProcess -Unique
)

foreach ($owningPid in $connections) {
    $targetPid = [int]$owningPid
    $current = Get-ProcessInfoById -ProcessId $targetPid

    while ($null -ne $current -and $current.ParentProcessId) {
        $parent = Get-ProcessInfoById -ProcessId ([int]$current.ParentProcessId)
        if ($null -eq $parent) {
            break
        }
        if ($selfAncestors.Contains([int]$parent.ProcessId)) {
            break
        }
        if (-not (Test-ProjectLauncher -ProcessInfo $parent)) {
            break
        }

        $targetPid = [int]$parent.ProcessId
        $current = $parent
    }

    & taskkill /F /T /PID $targetPid | Out-Null
}

Start-Sleep -Milliseconds 500

$remaining = @(
    Get-NetTCPConnection -LocalPort $Port -State Listen |
        Select-Object -ExpandProperty OwningProcess -Unique
)

foreach ($remainingPid in $remaining) {
    Write-Output "[WARN] Port $Port is still held by PID $remainingPid."
}

if ($remaining.Count -gt 0) {
    exit 1
}

exit 0
