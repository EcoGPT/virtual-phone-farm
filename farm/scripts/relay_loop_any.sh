#!/bin/zsh
# relay_loop_any.sh <port> <sticky-index> [logname] [direct|mitm|<upstream-socks host:port>]
cd /Users/eco/repos/.worktrees/ecogpt-mono/e3-357bb93e-131b76d386e834c4
export WEBSHARE_PASSWORD=5wpimvv9t1im
PORT=${1:-1081}; IDX=${2:-0}; NAME=${3:-socksrelay}; MODE=${4:-}
while true; do
  if [ "$MODE" = "direct" ]; then
    /usr/bin/env python3 -I tmp/vphone/scripts/socksrelay.py --port $PORT --direct --log "$PWD/tmp/vphone/logs/$NAME.log" >> tmp/vphone/logs/$NAME.out 2>> tmp/vphone/logs/$NAME.err
  elif [[ "$MODE" == *:* ]]; then
    /usr/bin/env python3 -I tmp/vphone/scripts/socksrelay.py --port $PORT --upstream-socks "$MODE" --log "$PWD/tmp/vphone/logs/$NAME.log" >> tmp/vphone/logs/$NAME.out 2>> tmp/vphone/logs/$NAME.err
  else
    /usr/bin/env python3 -I tmp/vphone/scripts/socksrelay.py --port $PORT --sticky-file "$PWD/tmp/vphone/webshare-sticky-endpoints.txt" --sticky-index $IDX --log "$PWD/tmp/vphone/logs/$NAME.log" >> tmp/vphone/logs/$NAME.out 2>> tmp/vphone/logs/$NAME.err
  fi
  echo "$(date '+%H:%M:%S') relay $NAME exited rc=$?" >> tmp/vphone/logs/relay-loop.log
  sleep 1
done
