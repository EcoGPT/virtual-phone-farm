#!/bin/zsh
# launch_vm.sh <name> <api-port> — boot a VM detached under launchd so it survives tool/CLI restarts
cd /Users/eco/repos/.worktrees/ecogpt-mono/e3-357bb93e-131b76d386e834c4
NAME=${1:-phone-e}; APIPORT=${2:-8770}
export VPHONE_LIBRARY_ROOT=$PWD/tmp/vphone/root/machines
export VPHONE_ROOT=$PWD/tmp/vphone/root
export WEBSHARE_PASSWORD=5wpimvv9t1im
export VPHONE_API_TOKEN=phonefarm0123456789abcdef0123456789abcdef
exec ./tmp/vphone/release/VPhone.bundle/Contents/MacOS/vphone-cli vm launch "$NAME" --detach --api-listen 127.0.0.1:$APIPORT
