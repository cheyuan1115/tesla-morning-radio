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

$tsStart = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
Add-Content -Path $LogFile -Value "===== [$tsStart] Starting daily agy radio run =====" -Encoding UTF8

$prompt = Get-Content -Path $PromptFile -Raw -Encoding UTF8

# Run agy non-interactively with prompt piped over UTF-8 stdin and capture all output to daily_agent.log
$prompt | & $AgyExe --dangerously-skip-permissions --print-timeout 55m --print 2>&1 | ForEach-Object {
    Add-Content -Path $LogFile -Value ($_.ToString()) -Encoding UTF8
}
$exitCode = $LASTEXITCODE

$tsEnd = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
Add-Content -Path $LogFile -Value "===== [$tsEnd] Finished daily agy radio run (exit=$exitCode) =====" -Encoding UTF8
exit $exitCode
