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

$prompt = Get-Content -Path $PromptFile -Raw -Encoding UTF8

# Run agy non-interactively and capture all output to daily_agent.log
& $AgyExe --dangerously-skip-permissions --print-timeout 130m --print "請完整讀取並嚴格執行 daily_agent_prompt.txt 裡的全部步驟，不要跳過任何一步。" 2>&1 | ForEach-Object {
    Add-Content -Path $LogFile -Value ($_.ToString()) -Encoding UTF8
}
$exitCode = $LASTEXITCODE

$tsEnd = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
Add-Content -Path $LogFile -Value "===== [$tsEnd] Finished daily agy radio run (exit=$exitCode) =====" -Encoding UTF8
exit $exitCode
