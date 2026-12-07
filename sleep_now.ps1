$ErrorActionPreference = "Continue"
$OutputDir = "C:\antigravity\tesla-morning-radio\output"
New-Item -ItemType Directory -Path $OutputDir -Force | Out-Null
$LogFile = Join-Path $OutputDir "power_schedule.log"

$ts = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
Add-Content -Path $LogFile -Value "[$ts] Scheduled 23:00 S3 Sleep triggered" -Encoding UTF8
$timers = (powercfg /waketimers | Out-String).Trim()
Add-Content -Path $LogFile -Value $timers -Encoding UTF8

Add-Type -TypeDefinition @"
using System.Runtime.InteropServices;
public class WinPowerUtil {
    [DllImport("powrprof.dll", SetLastError = true)]
    public static extern bool SetSuspendState(bool hibernate, bool forceCritical, bool disableWakeEvent);
}
"@

# Enter S3 Standby (hibernate=$false, forceCritical=$false, disableWakeEvent=$false)
[WinPowerUtil]::SetSuspendState($false, $false, $false) | Out-Null
