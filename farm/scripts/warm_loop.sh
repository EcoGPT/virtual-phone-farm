#!/bin/zsh
# warm_loop.sh <vm> <relay-port> <end-epoch> — warm up the account on <vm> with humanized TikTok sessions
# (circadian: sessions every ~35-70 min, 4-12 min each, occasional longer breaks) until <end-epoch>.
cd /Users/eco/repos/.worktrees/ecogpt-mono/e3-357bb93e-131b76d386e834c4
VM=${1:-ios27}; PORT=${2:-1089}; END=${3:-0}
LOG=$PWD/tmp/vphone/logs/warm-$VM.log
echo "$(date '+%F %T') warm_loop start vm=$VM port=$PORT end=$END" >> $LOG
while true; do
  NOW=$(date +%s)
  if [ "$END" -gt 0 ] && [ "$NOW" -ge "$END" ]; then echo "$(date '+%F %T') warm_loop done" >> $LOG; break; fi
  # re-align geo/battery/dark to the current egress (egress rotates); ignore failures
  python3 tmp/vphone/scripts/healthcheck.py $VM $PORT 80 >> $LOG 2>&1
  # session length 4-12 min
  MINS=$((4 + (RANDOM % 9)))
  echo "$(date '+%F %T') session $MINS min" >> $LOG
  python3 tmp/vphone/scripts/warm.py $VM $MINS >> $LOG 2>&1
  # sleep 30-65 min between sessions (more at night: 21:00-07:00 local -> longer)
  HH=$(date +%H)
  SLEEP=$((30*60 + (RANDOM % 2100)))
  if [ "$HH" -ge 22 ] || [ "$HH" -lt 7 ]; then SLEEP=$((20*60 + (RANDOM % 2400))); fi
  # cap sleep to end time
  NOW=$(date +%s); LEFT=$((END - NOW))
  if [ "$END" -gt 0 ] && [ "$SLEEP" -gt "$LEFT" ]; then SLEEP=$LEFT; fi
  [ "$SLEEP" -lt 60 ] && SLEEP=60
  echo "$(date '+%F %T') sleep $SLEEP s" >> $LOG
  sleep $SLEEP
done
