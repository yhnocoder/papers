#!/bin/sh
state="${TMPDIR:-/tmp}/dev-lead-break-reminder"
rest_seconds=600
work_seconds=3000

now=$(date +%s)
first_line=$(jq -r '.prompt // ""' | sed -n '/[^[:space:]]/{s/^[[:space:]]*//;p;q;}')

case "$first_line" in
  '<task-notification'* | '<system-reminder'* | '[SYSTEM NOTIFICATION'* | 'Another Claude session sent a message'*) exit 0 ;;
esac

started=$now
last_message=0
last_reminder=0
[ -r "$state" ] && read -r started last_message last_reminder < "$state"

if [ $((now - last_message)) -ge "$rest_seconds" ]; then
  started=$now
  last_reminder=0
fi

if [ $((now - started)) -ge "$work_seconds" ] && [ $((now - last_reminder)) -ge "$rest_seconds" ]; then
  last_reminder=$now
  echo "[dev-lead] 用户已经连续工作 $(((now - started) / 60)) 分钟。"
fi

echo "$started $now $last_reminder" > "$state"
