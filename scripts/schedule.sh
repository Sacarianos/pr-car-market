#!/usr/bin/env bash
# Adds a Windows task that runs `car-market update` for this folder. Safe to run again.
# It checks every day at 7 PM, or as soon as the laptop is back on, and `--if-due` skips it until 3
# days after the last update. On battery it waits, up to 20 hours, until the laptop is plugged in.
set -euo pipefail
cd "$(dirname "$0")/.."

if [ "$(git rev-parse --git-dir)" != "$(git rev-parse --git-common-dir)" ]; then
  echo "run this from the main folder: a worktree and its data can be deleted" >&2
  exit 1
fi
test -f data/market.db || { echo "no data/market.db here" >&2; exit 1; }

encode() { iconv -t UTF-16LE | base64 -w0; }

log="data/update.log"
inside="cd $(printf %q "$PWD") && uv run --frozen car-market update --live --if-due >> $log 2>&1"
# Base64, so no quote in the folder's name can break the Windows command line.
inside64="$(printf %s "$inside" | base64 -w0)"
action="
# Asks Windows not to go to sleep while this runs. The screen can still turn off.
\$power = Add-Type -Name Power -Namespace Car -PassThru -MemberDefinition '[DllImport(\"kernel32.dll\")] public static extern uint SetThreadExecutionState(uint flags);'
Add-Type -AssemblyName System.Windows.Forms
\$until = (Get-Date).AddHours(20)
while ([System.Windows.Forms.SystemInformation]::PowerStatus.PowerLineStatus -eq 'Offline') {
  if ((Get-Date) -gt \$until) { exit 1 }
  Start-Sleep 300
}
\$null = \$power::SetThreadExecutionState([uint32]2147483649)
wsl.exe -d $WSL_DISTRO_NAME --exec bash -lc 'echo $inside64 | base64 -d | bash -l'
exit \$LASTEXITCODE"
action64="$(printf %s "$action" | encode)"

register="
\$ErrorActionPreference = 'Stop'
\$ProgressPreference = 'SilentlyContinue'
\$action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument '-NoProfile -NonInteractive -WindowStyle Hidden -EncodedCommand $action64'
\$triggers = (New-ScheduledTaskTrigger -Daily -At '7:00 PM'), (New-ScheduledTaskTrigger -AtLogOn -User \"\$env:USERDOMAIN\\\$env:USERNAME\")
\$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -WakeToRun -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 36)
\$null = Register-ScheduledTask -TaskName 'PR car market update' -Description 'Collects car ads about twice a week. Made by scripts/schedule.sh in pr-car-market.' -Action \$action -Trigger \$triggers -Settings \$settings -Force
Get-ScheduledTaskInfo -TaskName 'PR car market update' | Format-List TaskName, NextRunTime
"
powershell.exe -NoProfile -NonInteractive -EncodedCommand "$(printf %s "$register" | encode)"
echo "The log is $PWD/$log"
echo "To stop it: powershell.exe -Command \"Unregister-ScheduledTask 'PR car market update'\""
