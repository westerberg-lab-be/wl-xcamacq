#!/bin/bash
# The night's timing runs, one at a time.
D=$(cd "$(dirname "$0")" && pwd); . $D/specenv.sh
until_past() { while [ $(date +%s) -lt $(TZ=Europe/Brussels date -d "$1" +%s) ]; do sleep 20; done; }
cd $W/spec-fix; export PYTHONPATH=$PWD
pose() { $D/timed.sh pose-$1 $W/spec-env/bin/python tools/measure_pose.py --machine linux-nvidia --camera cameras/example.toml --out $W/out/pose --backbone $1; }
pose resnet_50; pose resnet_101
$D/timed.sh steps bash $D/steps.sh $W/spec-steps
touch $W/logs/first-half-done
until_past "2026-12-24 05:01"
pose hrnet_w32; pose hrnet_w48
touch $W/logs/queue-done
