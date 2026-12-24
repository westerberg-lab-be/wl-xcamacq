#!/bin/bash
# timed.sh NAME CMD...: run one timing command alone; log clock (with zone), sessions, load, top processes and GPU before and after.
# Refuses to start inside the no-timing windows (04:20-04:55 and 16:15-16:45 CET, 24 December 2026, with 5 minutes' margin),
# and says so when a run overlapped one: such a run is to be repeated.
. "$(dirname "$0")/env.sh"; n=$1; shift; L=$W/logs/$n.context.txt
now() { echo $((10#$(TZ=Europe/Brussels date +%H)*60+10#$(TZ=Europe/Brussels date +%M))); }
t0=$(now); s0=$(date +%s)
for w in "255 300" "970 1010"; do set -- $w "$@"; if [ $t0 -ge $1 ] && [ $t0 -lt $2 ]; then echo "in a no-timing window: not run" | tee $L; exit 9; fi; shift 2; done
snap() { echo "== $1 $(TZ=Europe/Brussels date '+%F %T %Z')"; echo "interactive sessions: $(who | grep -vc plasmalogin)"; uptime | sed 's/.*load/load/'; ps -eo pcpu,stat,comm --sort=-pcpu | head -6; nvidia-smi --query-gpu=name,driver_version,pstate,clocks.sm,clocks.mem,temperature.gpu,power.draw,utilization.gpu,memory.used --format=csv; }
{ snap before; echo "command: $(printf '%s ' "$@" | sed "s#$W#<folder>#g")"; } > $L
"$@" > $W/logs/$n.log 2>&1; rc=$?
t1=$((t0+($(date +%s)-s0)/60)); o=no
for w in "255 300" "970 1010" "1695 1740" "2410 2450"; do a=${w% *}; b=${w#* }; [ $t0 -lt $b ] && [ $t1 -ge $a ] && o="YES: repeat"; done
{ echo "exit $rc"; snap after; echo "overlapped a no-timing window: $o"; } >> $L; exit $rc
