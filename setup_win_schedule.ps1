$ErrorActionPreference = "Stop"

# 1. Power plan: keep awake during daytime (05:00-23:00), disable 2-min unattended re-sleep, allow RTC wake timers
powercfg /change standby-timeout-ac 0
powercfg /change hibernate-timeout-ac 0
powercfg /setacvalueindex SCHEME_CURRENT SUB_SLEEP 7bc4a2f9-d8fc-4469-b07b-33eb785aaca0 0
powercfg /setacvalueindex SCHEME_CURRENT SUB_SLEEP RTCWAKE 1
powercfg /setactive SCHEME_CURRENT

# 2. Remove old one-time/weekend-only tasks if present
foreach ($old in @("TeslaMorningRadioE2ETest", "TeslaMorningRadioWeekendWake", "TeslaMorningRadioSat1219", "TeslaMorningRadioSun1220")) {
    Unregister-ScheduledTask -TaskName $old -Confirm:$false -ErrorAction SilentlyContinue
}

# 3. Register daily 23:00 S3 Sleep task (SYSTEM, StartWhenAvailable=$false so missed sleep never fires at 05:00!)
$actSleep = New-ScheduledTaskAction -Execute "powershell.exe" -Argument '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "C:\antigravity\tesla-morning-radio\sleep_now.ps1"'
$trigSleep = New-ScheduledTaskTrigger -Daily -At "23:00"
$prinSleep = New-ScheduledTaskPrincipal -UserId "NT AUTHORITY\SYSTEM" -LogonType ServiceAccount -RunLevel Highest
$setSleep = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 5) -MultipleInstances IgnoreNew
$setSleep.StartWhenAvailable = $false
Register-ScheduledTask -TaskName "TeslaMorningRadioNightSleep" -Action $actSleep -Trigger $trigSleep -Principal $prinSleep -Settings $setSleep -Force | Out-Null

# 4. Daily 7-days-a-week (year-round) 05:00 wake + radio task (S4U = runs whether user is logged on or not)
$actDaily = New-ScheduledTaskAction -Execute "powershell.exe" -Argument '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "C:\antigravity\tesla-morning-radio\run_daily_agent.ps1"'
$trigDaily = New-ScheduledTaskTrigger -Daily -At "05:00"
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
