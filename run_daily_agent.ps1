$ErrorActionPreference = "Continue"

# Ensure UTF-8 encoding for console, pipes, and Python subprocesses
chcp 65001 | Out-Null
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
[Console]::InputEncoding = $utf8NoBom
[Console]::OutputEncoding = $utf8NoBom
$OutputEncoding = $utf8NoBom
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"

# Refresh PATH from Machine + User so ffmpeg, git, and agy are always found in Task Scheduler
$env:Path = [System.Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path", "User")

$ProjectDir = "C:\antigravity\tesla-morning-radio"
$OutputDir = Join-Path $ProjectDir "output"
$LogFile = Join-Path $OutputDir "daily_agent.log"
$PromptFile = Join-Path $ProjectDir "daily_agent_prompt.txt"
$AgyExe = "C:\Users\user\AppData\Local\agy\bin\agy.exe"

Set-Location $ProjectDir
New-Item -ItemType Directory -Path $OutputDir -Force | Out-Null

# Wait up to 60s for network after RTC wake from S3 sleep
for ($i = 0; $i -lt 20; $i++) {
    if (Test-Connection -ComputerName "github.com" -Count 1 -Quiet -ErrorAction SilentlyContinue) {
        break
    }
    Start-Sleep -Seconds 3
}

# Auto-sync latest scripts/pronunciation/personas from origin/main before each daily run
git pull --ff-only origin main 2>&1 | Out-Null

$tsStart = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
Add-Content -Path $LogFile -Value "===== [$tsStart] Starting daily agy radio run =====" -Encoding UTF8

# Prevent Windows idle sleep while this unattended daily pipeline is actively rendering
try {
    Add-Type -Namespace Win32Radio -Name Power -MemberDefinition '[DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint esFlags);' -ErrorAction SilentlyContinue
    [Win32Radio.Power]::SetThreadExecutionState(0x80000001) | Out-Null
} catch {}

$todayStr = Get-Date -Format "yyyy-MM-dd"
$todayMp3 = Join-Path $OutputDir "${todayStr}_eric_peggy_final.mp3"
$dailyPrompt = "請完整讀取並嚴格執行 daily_agent_prompt.txt 裡的全部步驟，不要跳過任何一步。"

# Tier 1: Primary agy model (full Spotify + YouTube 24fps NVENC pipeline)
& $AgyExe --dangerously-skip-permissions --print-timeout 130m --print $dailyPrompt 2>&1 | ForEach-Object {
    Add-Content -Path $LogFile -Value ($_.ToString()) -Encoding UTF8
}
$exitCode = $LASTEXITCODE

# Tier 2a: Fallback to separate Claude quota pool if Tier 1 failed
if (($exitCode -ne 0) -and -not (Test-Path $todayMp3)) {
    $tsFb1 = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    Add-Content -Path $LogFile -Value "===== [$tsFb1] Tier 1 failed (exit=$exitCode); retrying with --model 'Claude Sonnet 5.5 (Medium)' =====" -Encoding UTF8
    & $AgyExe --dangerously-skip-permissions --model "Claude Sonnet 5.5 (Medium)" --print-timeout 130m --print $dailyPrompt 2>&1 | ForEach-Object {
        Add-Content -Path $LogFile -Value ($_.ToString()) -Encoding UTF8
    }
    $exitCode = $LASTEXITCODE
}

# Tier 2b: Fallback to lightweight Gemini Carbon pool if Tier 2a also failed
if (($exitCode -ne 0) -and -not (Test-Path $todayMp3)) {
    $tsFb1b = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    Add-Content -Path $LogFile -Value "===== [$tsFb1b] Tier 2a failed (exit=$exitCode); retrying with --model 'Gemini 4 Carbon (Medium)' =====" -Encoding UTF8
    & $AgyExe --dangerously-skip-permissions --model "Gemini 4 Carbon (Medium)" --print-timeout 130m --print $dailyPrompt 2>&1 | ForEach-Object {
        Add-Content -Path $LogFile -Value ($_.ToString()) -Encoding UTF8
    }
    $exitCode = $LASTEXITCODE
}

# Tier 3: Ultimate API fallback (bypass agy entirely using GEMINI_API_KEY in .env so Spotify NEVER misses a day)
if (($exitCode -ne 0) -and -not (Test-Path $todayMp3)) {
    $tsFb2 = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    Add-Content -Path $LogFile -Value "===== [$tsFb2] Tier 2 failed (exit=$exitCode); falling back to direct Gemini API pipeline =====" -Encoding UTF8
    & (Join-Path $ProjectDir ".venv\Scripts\python.exe") (Join-Path $ProjectDir "run_win_couple_episode.py") --out $todayMp3 --publish 2>&1 | ForEach-Object {
        Add-Content -Path $LogFile -Value ($_.ToString()) -Encoding UTF8
    }
    $exitCode = $LASTEXITCODE
}

try {
    [Win32Radio.Power]::SetThreadExecutionState(0x80000000) | Out-Null
} catch {}

$tsEnd = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
Add-Content -Path $LogFile -Value "===== [$tsEnd] Finished daily agy radio run (exit=$exitCode) =====" -Encoding UTF8
exit $exitCode
