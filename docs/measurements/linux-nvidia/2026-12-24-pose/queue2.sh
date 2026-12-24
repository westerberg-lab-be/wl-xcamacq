#!/bin/bash
# Second queue: steps and a batch-normalized ResNet-50 before the 04:20-04:55 CET window; the HRNet grid after it.
D=$(cd "$(dirname "$0")" && pwd); . $D/specenv.sh
until_past() { while [ $(date +%s) -lt $(TZ=Europe/Brussels date -d "$1" +%s) ]; do sleep 20; done; }
rm -rf $W/nets
$D/timed.sh steps bash $D/steps.sh $W/spec-steps
cd $W/spec-fix; export PYTHONPATH=$PWD
for s in 640x400 960x600; do d=$W/nets/bn-resnet_50-$s
python -c "import sys; sys.modules['deeplabcut']=None; sys.path.insert(0,'tools'); import make_timing_net as m; from pathlib import Path; w,h=map(int,'$s'.split('x')); print(m.build('resnet_50',w,h,Path('$d'))['built_by'])"
$D/timed.sh bn-$s $W/spec-env/bin/python tools/measure_pose.py --machine linux-nvidia --camera cameras/example.toml --out $W/out/bn-$s --model $d; done
touch $W/logs/gap-done
until_past "2026-12-24 05:01"
pose() { $D/timed.sh pose-$1 $W/spec-env/bin/python tools/measure_pose.py --machine linux-nvidia --camera cameras/example.toml --out $W/out/pose --backbone $1; }
pose hrnet_w32; pose hrnet_w48
touch $W/logs/queue-done
