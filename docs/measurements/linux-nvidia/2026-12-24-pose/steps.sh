#!/bin/bash
# steps.sh CHECKOUT: where one set's time goes, FP16, each backbone at a third and half of 1920 x 1200. Run in a build with steps.patch.
. "$(dirname "$0")/specenv.sh"; cd $1; export PYTHONPATH=$PWD
for b in resnet_50 resnet_101 hrnet_w32 hrnet_w48; do for s in 640x400 960x600; do
  d=$W/nets/$b-$s; [ -d $d ] || python tools/make_timing_net.py --backbone $b --input $s --to $d 2>/dev/null | tail -1
  build/xspectator-engine --model $d --precision fp16 >/dev/null
  echo "== $b $s fp16"; build/xspectator-measure pose --engine tensorrt --model $d --precision fp16 --size 1920x1200 --sets 2000 --warmup 500 2>&1 | grep -E "steps|\"ms\"|median|p99|max" ; done; done
