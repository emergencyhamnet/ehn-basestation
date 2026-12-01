param(
    [ValidateSet('Install', 'Start', 'Stop', 'Restart', 'Status', 'Run')]
    [string]$Action = 'Status',
    [ValidateSet('All', 'Basestation', 'APRS')]
    [string]$Service = 'All'
)

$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$pythonExe = Join-Path $repoRoot '.venv\Scripts\python.exe'
$envFile = Join-Path $PSScriptRoot 'env\local-station.env'
$gatewayConfig = Join-Path $env:USERPROFILE '.ehn-aprs-gateway\config.json'
$logRoot = Join-Path $repoRoot 'var\logs\services'
$taskPath = '\EHN\'
$services = if ($Service -eq 'All') { @('APRS', 'Basestation') } else { @($Service) }
if ($Action -eq 'Stop' -and $Service -eq 'All') { $services = @('Basestation', 'APRS') }

function Get-ServiceProcesses([string]$Name) {
    $stateFile = Join-Path $logRoot "$Name.process.json"
    if (-not (Test-Path -LiteralPath $stateFile)) { return }
    $state = Get-Content -LiteralPath $stateFile -Raw | ConvertFrom-Json
    $root = Get-Process -Id $state.ProcessId -ErrorAction SilentlyContinue
    if (-not $root) { return }
    if ($root.StartTime.ToUniversalTime().Ticks -ne $state.StartTicks -or $root.Path -ne $pythonExe) {
        throw "$Name process record no longer identifies its Python process. Inspect before stopping."
    }
    $snapshot = @(Get-CimInstance Win32_Process | Select-Object ProcessId, ParentProcessId)
    $ids = @([int]$root.Id)
    for ($index = 0; $index -lt $ids.Count; $index++) {
        $ids += @($snapshot | Where-Object { $_.ParentProcessId -eq $ids[$index] -and $_.ProcessId -notin $ids } |
            ForEach-Object { [int]$_.ProcessId })
    }
    foreach ($processId in $ids) {
        $process = Get-Process -Id $processId -ErrorAction SilentlyContinue
        if ($process) {
            [pscustomobject]@{ ProcessId = $process.Id; StartTicks = $process.StartTime.ToUniversalTime().Ticks }
        }
    }
}

if ($Action -eq 'Run') {
    if ($Service -eq 'All') { throw 'Run requires a single service.' }
    if (-not (Test-Path -LiteralPath $pythonExe)) { throw "Python environment not found: $pythonExe" }
    New-Item -ItemType Directory -Path $logRoot -Force | Out-Null
    Set-Location $repoRoot
    $env:PYTHONPATH = Join-Path $repoRoot 'src'
    $env:PYTHONUNBUFFERED = '1'
    if ($Service -eq 'APRS') {
        $arguments = @('-m', 'ehn_aprs_gateway.server', '--host', '127.0.0.1',
            '--port', '18099', '--config', $gatewayConfig)
    } else {
        if (-not (Test-Path -LiteralPath $envFile)) { throw "Station profile not found: $envFile" }
        $arguments = @('-m', 'ehn_basestation.app.cli', '--env-file', $envFile,
            'run-workbench-preview', '--host', '127.0.0.1', '--port', '18098')
    }
    $argumentLine = ($arguments | ForEach-Object { '"' + $_.Replace('"', '\"') + '"' }) -join ' '
    for ($attempt = 0; $attempt -le 999; $attempt++) {
        $stamp = Get-Date -Format 'yyyyMMdd-HHmmss-fff'
        $stdout = Join-Path $logRoot "$Service-$stamp.stdout.log"
        $stderr = Join-Path $logRoot "$Service-$stamp.stderr.log"
        $process = Start-Process -FilePath $pythonExe -ArgumentList $argumentLine `
            -WorkingDirectory $repoRoot -NoNewWindow -RedirectStandardOutput $stdout `
            -RedirectStandardError $stderr -PassThru
        $handle = $process.Handle
        [pscustomobject]@{
            ProcessId = $process.Id; StartTicks = $process.StartTime.ToUniversalTime().Ticks
        } | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $logRoot "$Service.process.json")
        $process.WaitForExit()
        $code = $process.ExitCode
        if ($code -eq 0) { exit 0 }
        $message = "$Service exited with code $code (retry $attempt of 999)."
        Add-Content -LiteralPath $stderr -Value $message
        Write-Error "$message See $stderr" -ErrorAction Continue
        if ($attempt -lt 999) { Start-Sleep -Seconds 60 }
    }
    exit $code
}

Import-Module ScheduledTasks -ErrorAction Stop
if ($Action -eq 'Install') {
    if (-not (Test-Path -LiteralPath $pythonExe)) { throw "Python environment not found: $pythonExe" }
    $identity = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
    $principal = New-ScheduledTaskPrincipal -UserId $identity -LogonType Interactive -RunLevel Limited
    $settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew `
        -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 `
        -RestartInterval (New-TimeSpan -Minutes 1) -AllowStartIfOnBatteries `
        -DontStopIfGoingOnBatteries
    foreach ($name in $services) {
        $existing = Get-ScheduledTask -TaskPath $taskPath -TaskName $name -ErrorAction SilentlyContinue
        if ($existing) { throw "Task $taskPath$name already exists. Not overwriting it." }
    }
    $installed = @()
    try {
        foreach ($name in $services) {
            $powershell = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
            $arguments = "-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$PSCommandPath`" -Action Run -Service $name"
            $taskAction = New-ScheduledTaskAction -Execute $powershell -Argument $arguments -WorkingDirectory $repoRoot
            Register-ScheduledTask -TaskPath $taskPath -TaskName $name -Action $taskAction `
                -Principal $principal -Settings $settings `
                -Description "EHN $name; manual startup, restart after failure; logs in $logRoot" | Out-Null
            $installed += $name
        }
    } catch {
        foreach ($name in $installed) {
            Unregister-ScheduledTask -TaskPath $taskPath -TaskName $name -Confirm:$false
        }
        throw
    }
    foreach ($name in $installed) {
        Write-Output "Installed $taskPath$name (manual startup; no boot/sign-in trigger)."
    }
    return
}

if ($Action -eq 'Restart' -and $Service -eq 'All') {
    & $PSCommandPath -Action Stop -Service All
    & $PSCommandPath -Action Start -Service All
    return
}

foreach ($name in $services) {
    $task = Get-ScheduledTask -TaskPath $taskPath -TaskName $name -ErrorAction SilentlyContinue
    if (-not $task) { throw "Task $taskPath$name is not installed. Run this script with -Action Install first." }
    $port = if ($name -eq 'APRS') { 18099 } else { 18098 }
    $url = "http://127.0.0.1:$port"
    if ($Action -in @('Stop', 'Restart')) {
        $owned = @(Get-ServiceProcesses $name)
        if ($task.State -eq 'Running' -or $owned.Count -gt 0) {
            if ($name -eq 'APRS') {
                $request = [System.Net.HttpWebRequest]::Create("$url/api/v1/direwolf/stop")
                $request.Method = 'POST'
                $request.ContentLength = 0
                $request.Timeout = 15000
                $response = $request.GetResponse()
                $response.Close()
            }
            Stop-ScheduledTask -TaskPath $taskPath -TaskName $name
            [array]::Reverse($owned)
            foreach ($record in $owned) {
                $process = Get-Process -Id $record.ProcessId -ErrorAction SilentlyContinue
                if ($process) {
                    if ($process.StartTime.ToUniversalTime().Ticks -ne $record.StartTicks) {
                        throw "PID $($record.ProcessId) was reused. Refusing to stop an unrelated process."
                    }
                    Stop-Process -Id $record.ProcessId -ErrorAction Stop
                }
            }
            $deadline = (Get-Date).AddSeconds(20)
            do {
                Start-Sleep -Milliseconds 250
                $listeners = @(Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue)
            } while ($listeners.Count -gt 0 -and (Get-Date) -lt $deadline)
            if ($listeners.Count -gt 0) { throw "$name task stopped but port $port is still occupied. Inspect before restarting." }
        }
        $listeners = @(Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue)
        if ($listeners.Count -gt 0) { throw "$name task is not running but port $port is still occupied. Inspect the listener before proceeding." }
        Write-Output "Stopped $name."
    }
    if ($Action -in @('Start', 'Restart')) {
        $task = Get-ScheduledTask -TaskPath $taskPath -TaskName $name
        if ($task.State -ne 'Running') {
            $listeners = @(Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue)
            if ($listeners.Count -gt 0) { throw "Port $port is already occupied outside this task. Stop the existing $name process first." }
            Start-ScheduledTask -TaskPath $taskPath -TaskName $name
        }
        $endpoint = if ($name -eq 'APRS') { "$url/api/v1/status" } else { "$url/api/gateways/aprs-rf" }
        $deadline = (Get-Date).AddSeconds(30)
        $ready = $false
        $lastError = ''
        do {
            try {
                Invoke-RestMethod -Uri $endpoint -TimeoutSec 3 | Out-Null
                $ready = $true
            } catch [System.Net.WebException] {
                $lastError = $_.Exception.Message
                Start-Sleep -Milliseconds 500
            }
        } while (-not $ready -and (Get-Date) -lt $deadline)
        if (-not $ready) { throw "$name did not become HTTP-ready: $lastError. Check $logRoot and -Action Status." }
        Write-Output "$name is responding at $url."
    }
    if ($Action -eq 'Status') {
        $info = Get-ScheduledTaskInfo -TaskPath $taskPath -TaskName $name
        $endpoint = if ($name -eq 'APRS') { "$url/api/v1/status" } else { "$url/api/gateways/aprs-rf" }
        try {
            $http = Invoke-RestMethod -Uri $endpoint -TimeoutSec 5
            $health = if ($name -eq 'APRS') { $http.service_status } else { 'responding' }
            $detail = if ($name -eq 'APRS') { "receiver=$($http.receiver_status); modem=$($http.direwolf.status)" } else { "APRS=$($http.status)" }
        } catch [System.Net.WebException] {
            $health = 'unreachable'
            $detail = $_.Exception.Message
        }
        [pscustomobject]@{
            Service = $name; TaskState = $task.State; LastTaskResult = $info.LastTaskResult
            HTTP = $health; Detail = $detail; URL = $url; Logs = $logRoot
        }
    }
}
