param(
  [Parameter(Mandatory=$true)][string]$PythonExe,
  [string]$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
)
$ErrorActionPreference = 'Stop'
$pythonw = Join-Path (Split-Path -Parent $PythonExe) 'pythonw.exe'
if (-not (Test-Path -LiteralPath $pythonw)) {
  throw 'pythonw.exe is missing next to Python; refusing to register a console-visible refresh task.'
}

function New-TaskXml([string]$name, [string]$description, [string]$command,
                     [string]$arguments, [string]$triggers, [int]$minutes) {
  $sid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value
  $safeDescription = [System.Security.SecurityElement]::Escape($description)
  $safeCommand = [System.Security.SecurityElement]::Escape($command)
  $safeArguments = [System.Security.SecurityElement]::Escape($arguments)
  return @"
<Task version="1.4" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
 <RegistrationInfo><Description>$safeDescription</Description></RegistrationInfo>
 <Triggers>$triggers</Triggers>
 <Principals><Principal id="Author"><UserId>$sid</UserId><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal></Principals>
 <Settings>
  <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy><DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
  <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries><AllowHardTerminate>true</AllowHardTerminate>
  <StartWhenAvailable>true</StartWhenAvailable><RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>
  <AllowStartOnDemand>true</AllowStartOnDemand><Enabled>true</Enabled><Hidden>true</Hidden>
  <ExecutionTimeLimit>PT$($minutes)M</ExecutionTimeLimit><Priority>7</Priority>
 </Settings>
 <Actions Context="Author"><Exec><Command>$safeCommand</Command><Arguments>$safeArguments</Arguments></Exec></Actions>
</Task>
"@
}

$now = Get-Date
$nightStart = $now.Date.ToString('yyyy-MM-dd') + 'T00:00:00'
$dayStart = $now.Date.ToString('yyyy-MM-dd') + 'T08:00:00'
$nightTrigger = @"
<CalendarTrigger><StartBoundary>$nightStart</StartBoundary><Enabled>true</Enabled>
 <Repetition><Interval>PT4H</Interval><Duration>PT7H59M</Duration><StopAtDurationEnd>false</StopAtDurationEnd></Repetition>
 <ScheduleByDay><DaysInterval>1</DaysInterval></ScheduleByDay></CalendarTrigger>
<CalendarTrigger><StartBoundary>$dayStart</StartBoundary><Enabled>true</Enabled>
 <Repetition><Interval>PT15M</Interval><Duration>PT15H45M</Duration><StopAtDurationEnd>false</StopAtDurationEnd></Repetition>
 <ScheduleByDay><DaysInterval>1</DaysInterval></ScheduleByDay></CalendarTrigger>
"@
$epdRunner = Join-Path $PSScriptRoot 'runner.py'
$epdXml = New-TaskXml 'Codex EPD Dashboard' `
  'Fetch the private Codex dashboard and update NRF_EPD_BB57 over BLE in a hidden background process.' `
  $pythonw ('"' + $epdRunner + '"') $nightTrigger 12
Register-ScheduledTask -TaskName 'Codex EPD Dashboard' -Xml $epdXml -Force | Out-Null

$collectorStart = $now.AddMinutes(1).ToString("yyyy-MM-dd'T'HH:mm:ss")
$collectorTrigger = @"
<TimeTrigger><StartBoundary>$collectorStart</StartBoundary><Enabled>true</Enabled>
 <Repetition><Interval>PT10M</Interval><Duration>P3650D</Duration><StopAtDurationEnd>false</StopAtDurationEnd></Repetition>
</TimeTrigger>
"@
$collectorRunner = Join-Path $ProjectRoot 'collector\hidden_runner.py'
$collectorXml = New-TaskXml 'Codex Dashboard Usage Collector' `
  'Read local Codex rate limits and send only usage data to the private Apps Script bridge in a hidden background process.' `
  $pythonw ('"' + $collectorRunner + '"') $collectorTrigger 2
Register-ScheduledTask -TaskName 'Codex Dashboard Usage Collector' -Xml $collectorXml -Force | Out-Null

Write-Output 'Registered hidden dashboard and usage collector tasks.'

