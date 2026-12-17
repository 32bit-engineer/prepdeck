#!/usr/bin/env bash
cd "$(dirname "$0")"
if [ -f .pid ] && kill -0 "$(cat .pid)" 2>/dev/null; then kill "$(cat .pid)" && echo "Stopped (pid $(cat .pid))"; else echo "Not running"; fi
rm -f .pid
