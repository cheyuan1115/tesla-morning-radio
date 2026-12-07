#!/bin/zsh
set -euo pipefail

export PATH="/Users/ericchen/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
export LANG="en_US.UTF-8"
export LC_ALL="en_US.UTF-8"

cd /Users/ericchen/app/tesla-morning-radio
mkdir -p output

echo "===== [$(date '+%Y-%m-%d %H:%M:%S')] Starting daily agy radio run =====" >> output/daily_agent.log
PROMPT="$(cat /Users/ericchen/app/tesla-morning-radio/daily_agent_prompt.txt)"

/Users/ericchen/.local/bin/agy \
  --print \
  --dangerously-skip-permissions \
  --print-timeout 55m \
  "$PROMPT" >> output/daily_agent.log 2>&1

echo "===== [$(date '+%Y-%m-%d %H:%M:%S')] Finished daily agy radio run =====" >> output/daily_agent.log
