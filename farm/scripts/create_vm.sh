#!/bin/zsh
# create_vm.sh <name> [extra vm create args...] — run under launchd so tool restarts don't kill it
cd /Users/eco/repos/.worktrees/ecogpt-mono/e3-357bb93e-131b76d386e834c4
NAME=$1; shift
export VPHONE_LIBRARY_ROOT=$PWD/tmp/vphone/root/machines
export VPHONE_ROOT=$PWD/tmp/vphone/root
./tmp/vphone/release/VPhone.bundle/Contents/MacOS/vphone-cli vm create "$NAME" --cpu 4 --memory 6144 --network tunnel --unlock-at-startup on "$@"
echo "exit=$?"
