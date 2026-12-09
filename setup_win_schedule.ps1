$ErrorActionPreference = "Stop"

# 1. Power plan: keep awake during daytime (05:00-23:00), allow RTC wake timers
powercfg /change standby-timeout-ac 0
powercfg /change hibernate-timeout-ac 0
powercfg /setacvalueindex SCHEME_CURRENT SUB_SLEEP RTCWAKE 1
powercfg /setactive SCHEME_CURRENT

# 2. Remove old one-time E2E test task if present
Unregister-ScheduledTask -TaskName "TeslaMorningRadioE2ETest" -Confirm:$false -ErrorAction SilentlyContinue

# 3. Register daily 23:00 S3 Sleep task (SYSTEM, StartWhenAvailable=$false so missed sleep never fires at 05:00!)
$actSleep = New-ScheduledTaskAction -Execute "powershell.exe" -Argument '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "C:\antigravity\tesla-morning-radio\sleep_now.ps1"'
$trigSleep = New-ScheduledTaskTrigger -Daily -At "23:00"
$prinSleep = New-ScheduledTaskPrincipal -UserId "NT AUTHORITY\SYSTEM" -LogonType ServiceAccount -RunLevel Highest
$setSleep = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 5) -MultipleInstances IgnoreNew
$setSleep.StartWhenAvailable = $false
Register-ScheduledTask -TaskName "TeslaMorningRadioNightSleep" -Action $actSleep -Trigger $trigSleep -Principal $prinSleep -Settings $setSleep -Force | Out-Null

# 4. Update weekday-only (Mon-Fri) 05:00 wake + radio task (Sat/Sun paused; S4U = runs whether user is logged on or not)
$actDaily = New-ScheduledTaskAction -Execute "powershell.exe" -Argument '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "C:\antigravity\tesla-morning-radio\run_daily_agent.ps1"'
$trigDaily = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday -At "05:00"
$prinDaily = New-ScheduledTaskPrincipal -UserId "user" -LogonType S4U -RunLevel Highest
$setDaily = New-ScheduledTaskSettingsSet -WakeToRun -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 3) -RestartCount 1 -RestartInterval (New-TimeSpan -Minutes 5) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName "TeslaMorningRadioDaily" -Action $actDaily -Trigger $trigDaily -Principal $prinDaily -Settings $setDaily -Force | Out-Null

Write-Host "=== SCHEDULED TASKS ==="
foreach ($name in @("TeslaMorningRadioDaily", "TeslaMorningRadioNightSleep")) {
    $t = Get-ScheduledTask -TaskName $name
    $info = Get-ScheduledTaskInfo -TaskName $name
    Write-Host ("{0} | State={1} | Logon={2} | WakeToRun={3} | StartWhenAvail={4} | NextRun={5}" -f $name, $t.State, $t.Principal.LogonType, $t.Settings.WakeToRun, $t.Settings.StartWhenAvailable, $info.NextRunTime)
}
Write-Host "=== WAKE TIMERS ==="
powercfg /waketimers
